# 모두비전 시장 비교 재점검 · 2026년 12월 21일

## 1. 한 페이지 요약

**내부 시범은 한 품목의 양품·불량 분류로 시작하고, 사람이 전량 확인하기를 권합니다.** 현장 자료에서 놓친 불량 수와 한 교대의 재검 소요 시간을 함께 확인하기 전에는 자동 출하나 인력 절감의 근거가 부족합니다. [12월 19일 구매자 평가](../rebuild/buyer-evaluation-2026-12-19.md)에서 한 분류 모델은 66장 중 64장을 맞혔지만, 별도 폴더 검사 51장 중 45장이 재검이었고 합격은 0장이었습니다.

[12월 17일 원표](market-benchmark-claude-2026-12-17.md) `b553302d6` 이후 1,157개 커밋을 포함한 통합판 `8a7c9bd985a4598306d7fb6101728b6fd7d4d59d`을 대조했습니다. **상향 4개, 유지 158개, 하향 14개**입니다. 상향 중 3개는 새로 지원한 기능이며 1개는 종전 누락을 바로잡았습니다. 하향에는 기존 제약과 비교 근거를 다시 평가한 결과도 포함됩니다.

| 상태 | 12월 17일 | 12월 21일 | 증감 |
|---|---:|---:|---:|
| 앞섬 | 35 | 28 | −7 |
| 동등 | 83 | 80 | −3 |
| 부분 | 28 | 42 | +14 |
| 없음 | 30 | 26 | −4 |
| 합계 | 176 | 176 | 0 |

- **부품 코드 판독(65번), MQTT 발행(134번), Windows 라인 PC 설치(166번)**가 추가됐습니다. 기존 하드웨어 트리거(135번)도 인정했습니다. 네 항목 모두 부분입니다. 점수 분포가 보류 기준을 넘으면 자동 합격을 보류하고, 연속 입력으로 다음 사진을 합격시키지 않도록 막습니다. 빠른 분류의 근거 그림, 승인 대상 대조, 서버 폴더 권한도 개선됐습니다. 이들 개선은 기존 등급에 포함됩니다.
- **라인의 제약**은 명확합니다. 실제 검사 서버에서 모의 통신 8가지가 통과했지만 서버는 라인 사진을 한 번에 한 장만 판정합니다. 겹치면 즉시 재검입니다(121번, 동등 → 부분). Windows 라인 PC 절차가 생겼고 서버 운영체제는 미정입니다. 실물 구매와 외부 배포용 사용권 심사는 보류합니다.
- 기존 권고 30건은 완료 3건, 일부 완료 13건, 미착수 14건입니다. **비교 제품 20개**의 공식 자료에서 12월 17일 뒤 등급을 바꿀 발표를 확인하지 못했습니다. 원표의 비교 제품 열은 유지합니다.

| 순위 | 다음 개발 과제 | 완료 조건 |
|---:|---|---|
| 1 | 감독 시범 전량 확인 고정 | 모델 교체·재시작 뒤에도 100% 확인 유지 |
| 2 | 품목별 독립 평가표 | 놓친 불량·미확인·재검 부담을 분모와 함께 판정 |
| 3 | 재검 인수인계 | 교대 시 미처리 사진과 원본 없는 부품까지 대조 |
| 4 | 라인 처리 시간과 과부하 | 시간 초과·바쁨을 성공 처리량과 분리 |
| 5 | Windows 라인 PC 설치 점검 | 설치부터 재시작·복구까지 한 번에 진단 |
| 6 | 시운전 기록 조회 | 통신 방식별 성공·실패·미시험 구분 |
| 7 | 부품별 최종 결과 대조 | 서버 판정과 PLC 응답 및 통보 차이 추적 |
| 8 | 현장 사진 이상 시 재검 | 익숙하지 않은 입력 한 장도 보수적으로 처리 |
| 9 | 오판정에서 이름표 검토 요청 | 원래 정답을 보존하고 다른 사람이 확인 |
| 10 | 업데이트 전후 판정 대조 | 동일 사진에서 새로 생긴 합격 위험을 차단 |

## 2. 무엇을 인정했는가

[원표 1.1절](market-benchmark-claude-2026-12-17.md#11-우리-제품의-상태-판정)과 당시 표의 적용 사례를 따랐습니다. **없음**은 코드와 설명서 모두에서 찾지 못했거나 코드만 남고 현재 화면과 설명서 어디에서도 제공하지 않는 경우입니다. 범위가 좁거나 모의 장치에서만 시험했거나 별도 관리자 설치가 필요하거나 알려진 제약이 크면 **부분**입니다. 비교 제품의 일반 수준이면 **동등**, 공개 문서에서 대응 기능을 찾지 못했거나 우리 절차가 더 엄격하면 잠정 **앞섬**입니다. 경쟁 제품의 미확인은 부재를 뜻하지 않습니다.

웹에서 쓰는 기능은 조작 화면과 제품 내 도움말도 근거로 삼았습니다. 라인 PC 수집기·게이트웨이, 연동 예제, 서버 설치·운영은 원래 실행하는 환경의 프로그램과 함께 제공하는 안내로 확인했습니다. 사용 조건과 소스 공개는 원표처럼 `LICENSE`와 `README.md`를 적용했습니다. 설명서에 세부 조작법이 빠진 항목은 따로 정리했습니다.

- 대조 경로는 `web/src/App.tsx:245–309`의 화면, `web/src/screens/admin/AdminScreen.tsx:125–173`의 관리 메뉴, `web/src/messages.help.ts:9–25`의 설명서 목록에서 시작했습니다. 변경 이력과 관련 코드·설명서 본문을 읽었습니다. 원표와 같은 번호로 7절에 실행 경로와 근거를 적었습니다.
- [제품 상태](../STATUS.md) 61–65행과 과업 조건에 따라 실물 PLC·카메라·MES, C# 클라이언트 빌드, 실제 도우미 공급자, 고객용 오프라인 묶음은 미확인으로 유지합니다. 현행 62행에는 .NET 8 빌드·Checks 기록 링크가 추가돼 있습니다. 이번에 해당 빌드를 확인하지 않았습니다.
- 이번 조사는 정적 검토입니다. 시험·빌드·브라우저 실행, 화면 캡처, 개발 서버 접속을 하지 않았습니다. 아래 수치는 해당 문서에 기록된 판본의 결과이며, 통합판의 별도 검증 결과는 포함하지 않습니다.

### 12월 17일보다 등급이 달라진 18개 항목

| 이전 → 현재 | 수 | 7절 행 번호 | 판단 근거 |
|---|---:|---|---|
| 없음 → 부분 | 4 | 65, 134, 135, 166 | 65·134·166번은 신규 지원입니다. 135번은 당시에도 하드웨어 트리거를 지원했습니다. |
| 앞섬 → 동등 | 4 | 41, 98, 156, 157 | 경쟁 제품에도 대응 기능이 있고 우위를 입증할 근거가 부족했습니다. |
| 앞섬 → 부분 | 3 | 136, 138, 176 | 실물·실제 공급자 미확인 또는 별도 설치라는 기존 제약을 반영했습니다. |
| 동등 → 부분 | 7 | 15, 24, 35, 51, 62, 63, 121 | 121번은 단일 작업자 제한을 확인했고, 나머지는 원표가 과대평가한 동작 범위와 실험 결과를 반영했습니다. |

웹 화면과 설명서 양쪽에서 확인한 범위만 인정한 초판(`6d0417b3e`)과 비교하면 **30개**가 다릅니다(5, 12, 13, 44, 45, 60, 71, 94, 95, 124–131, 134, 135, 140, 164–170, 172–174번).

172–174번은 원표와 같은 프로젝트 코드의 무상 이용·공개 범위로 평가했습니다. `LICENSE`는 기준일 이후 바뀌지 않았으며 `README.md:251`도 MIT 조건을 명시합니다. 원표에도 동글이 필요 없는 제품이나 가격을 공개한 제품은 있습니다. 세 항목의 앞섬은 원표와 같은 잠정 등급입니다. 외부 모델의 사용 조건과 지원 비용은 별도로 확인해야 합니다.

### 설명서 보완 목록

`git log -p b553302d6..8a7c9bd98`로 아래 일곱 항목의 화면과 설명서 변경을 대조했습니다. 관련 기능이나 안내가 삭제된 근거는 찾지 못했습니다. `69495ed86`은 가져오기 동선을 바꿨고, `2a5f796f2`는 학습 곡선 안내를 늘렸으며, `661860ad0`은 지표 해설을 화면에 추가했습니다. 아래는 현재 설명서에 더할 내용입니다.

| 번호 | 보완할 곳 | 추가할 설명 |
|---:|---|---|
| 5 | 품질 담당자 안내 3절 | 검사 유형별 내보내기 형식과 회전 박스 보존 여부, 공백이 있는 이름표의 DOTA 제약을 표로 정리합니다. |
| 44 | 품질 담당자 안내 6절 | 사진 변형 강도, 불량 종류별 가중치, 입력 크기를 따로 바꾸는 예와 지원 모델을 넣습니다. |
| 45 | 품질 담당자 안내 6절 | ‘개선 없이 기다릴 회차’와 최대 회차가 학습 종료 시점에 각각 미치는 영향을 설명합니다. |
| 60 | 품질 담당자 안내 4·6절 | PatchCore와 다른 알고리즘을 고르는 위치, 엔진·파일 준비 여부에 따라 선택이 제한되는 이유를 적습니다. |
| 71 | 가능한 범위와 한계 4절 | 설치 안내의 일반 CUDA 메모리 계산식과 사전 점검 예를 연결하고 미측정 모델을 표시합니다. 검사 시간 측정 장치와 학습 요구량을 구분합니다. |
| 94 | 품질 담당자 안내 5절 | 불량 종류별 찾음·놓침·오검출 수에서 정밀도와 재현율을 읽는 예를 넣고 분모가 없는 경우를 표시합니다. |
| 95 | 품질 담당자 안내 5절 | IoU, mAP50, mAP50–95의 기준과 위치를 찾지 못한 사진 수의 차이를 실제 예로 설명합니다. |

### 관리자가 서버 명령으로만 처리하는 작업

| 작업 | 서버에서 하는 일 | 웹에서 확인할 수 있는 범위 |
|---|---|---|
| 예약 백업 등록 | `references.md:138–144`에 따라 서비스와 타이머를 배치하고 `systemctl --user`로 등록합니다. | 예약 상태·다음 실행·마지막 성공을 확인합니다. |
| 다른 경로에 복원 | 서비스를 멈추고 같은 버전에서 아직 없는 경로를 지정해 `deploy/restore`를 실행합니다(`administrator.md:728`). | 복원 시각·대조 결과·재설정할 항목을 확인합니다. |
| 업그레이드 사전 점검과 복귀 | `deploy/upgrade:63–72`에서 사전 점검합니다. 실패하면 중지 상태에서 이전 코드와 백업을 함께 복구합니다(`docs/deploy.md:506–512`). | 백업 기록과 업데이트 후 확인 안내가 보입니다. |
| 출력 사본 보관 기간 | `MODU_INSPECTION_COPY_RETENTION_DAYS`를 설정하고 재시작합니다(`administrator.md:765`). | 최근 모델 보존 수량 설정은 별개입니다. 원본과 판정 기록은 계속 보관합니다. |
| 오프라인 묶음 점검 | 별도 경로로 받은 SHA-256과 아카이브를 대조하고 설치를 확인합니다(`references.md:42`, `docs/rebuild/offline-delivery.md:19–37`). | 설치 뒤 로그인과 프로젝트·판정을 확인할 수 있습니다. 외부 전달 승인은 보류 중입니다. |

Windows 라인 PC의 PowerShell 설치가 서버 관리 작업을 대신하지 않습니다. 내부 시범 일정에 서버 담당자와 백업·복원 점검 시간을 배정하십시오. 서버 운영체제는 미정입니다. Windows 서버를 택하면 현재 Linux의 systemd 타이머와 셸 절차를 옮기고 복구 과정을 검증해야 합니다.

## 3. 등급과 별도로 확인할 변화

**부품 코드 판독(65번).** [라인 연결 3절](../manual/line-connection.md) 228–240행에서 코드가 부품 번호로 전달되는 조건을 읽고, `web/src/screens/admin/DecisionsPanel.tsx:117,454–456,592`의 검색과 표시, [관리자 안내 5절](../manual/administrator.md) 542·554행의 조회와 내보내기를 대조하십시오. `f0cd0bd2f`에서 코드 연결을 추가했습니다. `integrations/tests/test_soak.py:166`의 `test_a_pass_reaches_the_plc_only_with_the_echo_of_the_read_code`는 응답의 번호 대조를 다룹니다. 번호가 없으면 서버의 합격도 라인에서는 재검이며, 불합격은 유지합니다. 화면에서 번호의 출처까지 보증할 수는 없습니다.

**MQTT와 트리거(134·135번).** [시운전 예행 기록](../rebuild/commissioning-2026-12-20/README.md) 27–36행에서 시운전 주제 142건, 운영 주제 0건, PLC와 직접 대조한 32건 중 32건 일치를 확인했습니다. `integrations/tests/test_mqtt_output.py:112`의 `test_broker_down_and_restart_fifo`는 연결 복구 뒤 발행 순서를 다룹니다. 트리거는 `b553302d6`의 [라인 연결](../manual/line-connection.md) 19행에도 있었습니다. 현재 설명서 214–216행은 카메라 시각 확인을 추가로 설명합니다. `web/src/screens/operation/OperationOverview.tsx:691`은 시운전 기간을 알리고 실제 연결은 게이트웨이와 수집기가 처리합니다.

**Windows 설치(166번).** `9db2e885b`에서 라인 PC용 서비스 지원을 통합했습니다. `integrations/windows/install.ps1:135,164`가 필요한 파일을 설치하고 서비스를 등록합니다. 제품 내 [라인 연결 2절](../manual/line-connection.md) 25–56행과 `web/src/messages.help.ts:22`에서 절차를 확인할 수 있습니다. Windows 실기 검증은 남았고 서버는 Linux 설치 경로만 제공합니다.

| 변화 | 바로 확인할 근거 | 등급에 미친 영향 |
|---|---|---|
| 점수 변화와 자동 합격 보류 | `web/src/screens/operation/DriftWatch.tsx:31`, [변화 감지](../manual/drift-watch.md) 19–46행 | 기준 30장·최근 측정 100개 미만이면 해당 항목은 판단 전입니다. 최근 최대 200장과 비교합니다. 78·111번은 이미 앞섬이고 67번의 한 장 판별과 다릅니다. |
| 작업자 확인 | `web/src/screens/inspection/ReviewMode.tsx:416,532,1021`, [검사 작업자 안내](../manual/inspector.md) 20·28·36행 | 0.4초 노출과 키 해제, 사진 변경 시 입력 취소를 적용합니다. 전량 확인을 강제하는 기능까지 입증하지는 않습니다. |
| 서버 폴더 | `47cc283d1`, `web/src/screens/admin/AllowedFolders.tsx:70`, 관리자 안내 189–194행 | 관리자가 허용 경로를 추가할 수 있습니다. 서비스 계정의 파일 권한은 별도로 필요합니다. 14번은 동등입니다. |
| 근거 그림과 승인 | [모델이 본 곳](../manual/where-the-model-looked.md) 12–17·41–42행, [품질 안내](../manual/quality.md) 238–244행 | 빠른 분류도 기여 위치를 보이지만 두 사람 확인에서는 가립니다. 이름표 변경 전 대상과 수량을 검토합니다. 품질 안내 421행의 위치 설명 미지원 문구는 전용 안내와 충돌합니다. |
| 자동 합격의 예외 | [자동 합격](../manual/auto-pass.md) 7–20행, 관리자 안내 371행, 제품 상태 36행 | 기본 저장 평가 불량 30장 이상·놓침 0장과 현장 확인을 구분합니다. 현행 안내는 담당자 예외를 허용하지 않습니다. 상태 문서의 과거 조기 허용 표현을 운영 절차로 쓰지 마십시오. |

### 처리량 재검토

[수정 내역](../rebuild/crosscheck-perf-2026-12-20.md) 9–14행에서 검사 간 세션 공유와 라인·이상 탐지 경로 캐시를 제거하고 서버당 라인 작업자를 한 명으로 제한했습니다. [라인 연결 6절](../manual/line-connection.md) 363행의 키별 분당 120회는 요청 한도입니다. 키를 더 발급해도 동시 판정 수가 늘지 않습니다. 겹치는 경우는 `backend/tests/test_crosscheck_perf_2026_12_20.py:340`의 `test_overlapping_line_photo_retains_busy_hold`에서 다룹니다.

[12월 20일 재측정](../rebuild/inspection-throughput-2026-12-19.md) 12–33·54–58행에서 첫 회차 CPU, 합성 1,280×960, 출처 1개, 경로·과제·판본별 12건을 비교했습니다. 기준판은 `86771e748`, 수정판은 `9c936c1a1`입니다. 12월 17일 대비 속도 차이로 해석할 수 없습니다.

| 경로 | 중앙값 변화(초) | 95백분위 변화(초) |
|---|---:|---:|
| 분류 HTTP | 0.23 → 0.24 | 0.25 → 0.28 |
| 분류 게이트웨이 | 0.30 → 0.30 | 0.31 → 0.31 |
| 이상 탐지 HTTP | 0.44 → 0.30 | 0.47 → 0.34 |
| 이상 탐지 게이트웨이 | 0.51 → 0.35 | 0.61 → 0.40 |

이 표본에서 95백분위는 최댓값입니다. 두 회차를 합쳐 각 판에서 바쁨 0/48이지만 출처가 하나였고 합격 사례도 없었습니다. GPU·검출·분할·동시 출처는 재측정하지 않았습니다. 88번은 한 장 시간 측정, 89번은 대상 장치 측정, 107번은 폴더 검사로 기능이 유지됩니다. 121번은 동시 요청 제약을 반영했습니다. [한계 4절](../manual/limits.md)의 과거 캐시 설명과 12월 19일 이전 개선율은 현행 라인 견적에 쓰지 않습니다.

## 4. 구매자가 도입을 거절할 이유 열 가지

번호는 원표 4.1절과 같습니다. 보류는 소유자가 정한 순서이며, 해소 여부와 구분했습니다.

| 번호·사유 | 12월 17일 이후 확인한 사실 | 남은 조건과 판단 |
|---|---|---|
| 1 실사진 성능 | [구매자 평가 1절](../rebuild/buyer-evaluation-2026-12-19.md)에 비공개 데이터 A의 분류·폴더 결과가 추가됐습니다. 오분류와 놓친 불량도 별도로 읽습니다(품질 안내 607–615행). | **유지.** 실사진 결과는 있으나 생산 적합성을 뒷받침하지 못합니다. 제품 상태 42행의 비공개 데이터 C는 양품 27장·불량 31장 모두 재검, 비공개 데이터 A 분할은 결함 22개 모두 누락입니다. 새 부품으로 따로 검증해야 합니다. |
| 2 실물 연동 | [12월 20일 예행 기록](../rebuild/commissioning-2026-12-20/README.md)에서 모의 8방식 통과, 잘못 연결한 한 방식은 첫 부품에서 실패, 총 9회 운영 주제 수신 0건입니다. 트리거와 MQTT를 연습할 수 있습니다. | **실물 구매 보류.** 정상 운전 프로그램의 배출·실물 시각·MES 수신은 미확인입니다. PROFINET·S7도 비어 있습니다. |
| 3 설치본 | Windows 10/11 x64 라인 수집기·게이트웨이 서비스 절차가 생겼고 서버는 [Windows 검토](../rebuild/windows-server-feasibility-2026-12-19.md) 42행에 이식 과제가 남았습니다. | **라인 PC는 Windows, 서버 운영체제 미정. 내부 사용 우선으로 사용권 검토 보류.** 고객 묶음 심사 표시 332건·70개 패키지는 남습니다. Windows 단독 판정 설치본으로 오인하지 마십시오. |
| 4 정렬·측정 | 현재 검사·제외 영역의 적용 판을 확인할 수 있습니다(품질 안내 398–415행). 회전 박스 판정으로 잘라내는 경로도 있습니다(580–586행). | **유지.** 기준 사진에 맞춘 검사 전 정렬, 치수·개수 규칙, 영역별 다른 모델을 추가한 근거가 없습니다. 위치가 고정된 공정으로 시범을 한정합니다. |
| 5 부품 추적 | 코드 3종과 부품 번호 대조가 추가됐습니다. 합성 JPEG 각 100회에서 판독 추가 시간의 95백분위는 DataMatrix 15.34, QR 21.11, Code 128 23.20 ms입니다(라인 연결 554행). | **일부 해소.** 실제 인쇄 불량·흐림·복수 코드와 기한을 확인해야 합니다. 별도 설치한 고정 영역 모바일 OCR은 추가 학습이 가능합니다. 혼동하는 글자 쌍의 분석이 남았습니다(5절 12번). |
| 6 사이클 시간 | 원표의 표준 설치 CPU 고정 설명은 정정합니다. 자동 장치 확인과 CPU 전환 사유를 봅니다(설치 참고 98–102행). 이번 재측정은 3절과 같습니다. | **유지.** GPU 자동 선택과 별도 가속기 설치는 구분합니다. INT8 미지원, 한 작업자, 집중 입력의 재검 부담 때문에 현장 기한 충족을 판단할 수 없습니다. |
| 7 지원 조직 | [시범 운영](../manual/pilot.md) 35행 이후에 일일 점검과 장애 대응이 있고 통합판에서 날짜별 집계 안내가 바뀌었습니다. | **외부 구매 사유 유지.** 운영 안내로 지원 시간·현장 인력·보안 인증이 보장되지 않습니다. 내부에서는 장애 접수자와 교대 책임자를 먼저 지정합니다. |
| 8 화면 언어 | 시운전·변화 감지·근거 지도 설명서가 추가됐습니다(`messages.help.ts:14,23,25`). 언어 전환은 찾지 못했습니다. | **유지.** 한국어 작업자 시범에 집중하고 다국어 작업장 확대 시 대상 언어를 정합니다. |
| 9 규제 요건 | 변경 전후와 확인 대상을 승인 카드로 검토합니다(품질 안내 238–244행). [보고서 3–4절](../manual/reports.md)은 서명·보관 범위를 구분합니다. | **유지.** 재인증 전자 서명, 전체 변경 불가 이력과 IQ·OQ·PQ 문서가 없습니다. 규제 적합성을 약속할 수 없습니다. |
| 10 여러 현장 관리 | 프로젝트 현황에서 시운전 기간과 변화 감지를 봅니다(`OperationOverview.tsx:691`, `DriftWatch.tsx:31`). | **유지.** 여러 서버의 장치·모델 목록과 정비 시간대별 배포·복귀가 없습니다. 같은 서버의 라인 키 추가로 병렬 용량도 늘지 않습니다. |

## 5. 원표 4.2절의 권고 30건

**완료 3건, 일부 완료 13건, 미착수 14건**입니다. 완료는 제안의 핵심 동작이 해당 범위에서 이어지는 경우입니다. 이행 일부가 기존에 있었거나 외부 도구만 구현된 경우에도 그 범위를 적었습니다. 미착수는 제안한 핵심 동작의 구현 근거를 찾지 못한 경우입니다. 문서 경로는 별도 표시가 없으면 `docs/manual/` 기준입니다.

| 번호 | 권고 | 판정 | 확인 근거와 남은 일 |
|---:|---|---|---|
| 1 | 실물 시운전 기록 | 일부 완료 | 4절 2번, commissioning.md:73–81. 모의 입회와 인쇄 양식이 있습니다. 실물은 보류합니다. |
| 2 | PLC 촬영 시작 | 일부 완료 | line-connection.md:352–363, commissioning.md:33. 부품 번호 유지와 촬영 신호를 연습했습니다. 실제 상승 에지와 배출까지 확인해야 합니다. |
| 3 | MQTT 발행 | 일부 완료 | line-connection.md:286–296. 인증·TLS·QoS 1·재전송과 주제 분리가 있습니다. 웹훅과 같은 메시지 서명 및 실제 MES 수신은 확인하지 못했습니다. |
| 4 | Siemens S7 | 미착수 | line-connection.md:17의 지원 목록과 133번에 S7 데이터 블록이 없습니다. |
| 5 | PROFINET | 미착수 | 같은 목록에 장치 모드·GSDML이 없습니다. EtherNet/IP 모드와 구분합니다. |
| 6 | Windows 단독 판정 설치본 | 일부 완료 | line-connection.md:23–80과 administrator.md:356–361. 서비스 설치와 패키지 생성은 따로 있습니다. 서버 없는 Windows 일괄 설치는 남았습니다. |
| 7 | C/C++ 내장 실행 | 미착수 | `integrations/cpp/inspect.cpp`는 요청 예입니다. 판정 DLL·SO를 직접 부르는 경로가 없습니다. |
| 8 | 기준 사진 정렬과 영역 이동 | 미착수 | quality.md:415, limits.md:23. 고정 영역과 검출 뒤 잘라내기만 확인했습니다. |
| 9 | 코드 판독과 판정 연결 | 완료 | 3절 65번, reports.md:28. 번호로 검색하고 내보내며 판독 실패로 합격을 내보내지 않습니다. 불합격은 유지합니다. 실물 검증은 1번에 남습니다. |
| 10 | 대상 장치별 시간 | 일부 완료 | quality.md:446–452, `messages.timing.ts:62`. 서버 장치와 측정 조건은 보이지만 배포 장치에서 재서 올리고 나란히 보는 절차가 없습니다. |
| 11 | INT8 동등성 | 미착수 | administrator.md:453에서 INT8을 제외합니다. 기존 가속 비교가 INT8을 다루지 않습니다. |
| 12 | 학습형 OCR | 일부 완료 | `docs/deploy.md:77`, quality.md:133, `web/src/messages.reading.ts:203–234`. 선택 환경에서 고정 영역 모바일 리더를 추가 학습하고 문자열 일치와 문자 정확도를 비교합니다. 혼동 글자 쌍은 확인하지 못했습니다. |
| 13 | 조립 관계 이상 | 미착수 | limits.md:20. 양품 대비 이상 영역을 표시하며 부품 누락·잘못된 배치 전용 과제는 없습니다. |
| 14 | 사진 단위 분포 밖 경고 | 일부 완료 | limits.md:20, drift-watch.md:31–38. 촬영 이상 의심과 묶음 비교가 있습니다. 모든 모델의 개별 사진 특징 거리 검사는 남습니다. |
| 15 | 점수 분포 감시 | 완료 | drift-watch.md:23–44,67. 평가 양품 대비 PSI와 두 표본 검정으로 경보·보류합니다. 운영 사진에 실제 불량이 늘어도 값이 변합니다. |
| 16 | 몇 장 확인 뒤 자동 제안 | 일부 완료 | quality.md:143–151,200. 3장부터 자체 시험이 가능하지만 사용자가 따로 실행·채택합니다. |
| 17 | 문자·예시 지시로 제안 | 미착수 | quality.md:145–153. 상관 기반 유사 영역과 박스 윤곽은 개방 어휘 검출을 제공하지 않습니다. |
| 18 | 오판정에서 검토 배정 | 일부 완료 | quality.md:543–544, labelling-guide.md:64. 사유를 남긴 수정과 별도 검토 배정이 있습니다. 오판정에서 다른 사람에게 즉시 보내고 회신받는 연결이 빠졌습니다. |
| 19 | 불량 종류별 기준 | 미착수 | quality.md:605–620. 양품·불합격 기준은 구분하지만 불량 종류마다 기준을 두는 조작이 없습니다. |
| 20 | 새 종류만 추가 학습 | 미착수 | quality.md:421, administrator.md:345. 고정 비교와 일반 이어 학습은 새 출력 종류를 더하는 증분 학습이 아닙니다. |
| 21 | 장치 배포와 정비 시간 | 미착수 | quality.md:423. 기존 파일은 설정을 바꿔도 갱신되지 않습니다. |
| 22 | 영어 화면 | 미착수 | `web/src/messages.ts:1`, `messages.help.ts:10–25`. 영어 화면과 같은 언어의 안내서 선택이 없습니다. |
| 23 | 전자 서명·규제 추적 | 미착수 | reports.md:90–101. 인쇄 서명란이 있고 전자 서명 절차는 없습니다. |
| 24 | 전체 감사 로그 | 일부 완료 | auto-pass.md:16,133, administrator.md:552. 기준과 지정 이력 및 결정 기록은 있으나 단일 로그·외부 전송 경로가 없습니다. |
| 25 | 2단계 인증·IP 제한 | 미착수 | references.md:66–82. OIDC와 로그인 유지 설정 외에 제품 자체의 두 기능은 찾지 못했습니다. |
| 26 | 컨테이너 설치본 | 일부 완료 | `deploy/offline/compose.yaml`, 제품 상태 63행. 구성은 있으나 발행은 보류합니다. |
| 27 | 업그레이드 후 판정 보장 | 일부 완료 | administrator.md:417–426, references.md:152. 근거 변경 시 재검과 이력 대조가 있습니다. 같은 사진으로 양 버전을 실행한 기록이 설치 전 점검에 없습니다. |
| 28 | 여러 GPU에 작업 분산 | 완료 | `web/src/screens/admin/GpuPanel.tsx:226–251`, administrator.md:817–819. 허용 장치와 동시 수를 정하고 작업당 한 장을 배정합니다. 기존 기능을 포함하며 이번에 다중 GPU를 실행하지 않았습니다. |
| 29 | 특징 공간 탐색 | 미착수 | data-organize.md:9–35. 조건 검색과 추천 순서는 있으나 2차원 임베딩에서 사진 묶음을 고르는 화면은 없습니다. |
| 30 | 표준 시범 패키지 | 일부 완료 | pilot.md:5–35, reports.md:48–72. 범위·점검·보고는 있습니다. 기간·성공 기준·중단 승인자 합의 양식이 남았습니다. |

## 6. 내부 사용 전 개발 순서와 병렬 작업 범위

S는 하루, M은 며칠, L은 1주 이상입니다. 개발 규모에 현장 자료 수집·승인 대기 시간은 넣지 않았습니다. 아래 경로는 작업 범위 제안입니다. 화면은 기존 색·간격·버튼을 유지하고 상태, 사유, 다음 조치 순으로 짧은 합니다체를 씁니다. 수치 미확인은 0과 구분합니다. 기존 모듈과 공개 구성 요소부터 활용하며 별도 가중치를 자동으로 받지 않습니다.

| 묶음·순위 | 개발 내용과 완료 조건 | 영향받는 사람과 이유 | 규모 | 담당 화면·모듈 | 코드 외 조건 |
|---|---|---|:---:|---|---|
| A 1 | 감독 시범을 시작하면 기존 100% 표본 확인을 고정하고 재시작·모델 교체 뒤에도 유지합니다. 종료 시 책임자와 사유를 기록합니다. | 품질 책임자가 자동 합격 요건 충족 직후에도 전량 확인 약속을 지킬 수 있습니다. | M | 운영 기준 PassSettings, field_settings, auto-pass.md | 종료 권한 결정. 장비 불필요 |
| A 2 | 모델·기준을 고정한 뒤 새 부품으로 판정표를 만듭니다. 불량 부품 중 합격 후보, 확인 전 건수, 총 재검 시간, 교대 처리 가능 건수를 함께 적습니다. 놓침 1건 또는 근거 부족이면 확대를 보류합니다. | 품질 담당자가 높은 전체 정확도에 가려진 위험과 인력 부담을 확인합니다. | M | ReportButton, reports, reports.md | 독립 정답·교대 자료, 재검 한도 결정 |
| B 3 | 교대 시 맡은 사람·기한·미처리·사진 없는 라인 기록을 한 목록에서 대조하고 확인된 항목만 닫습니다. | 검사자는 다음 교대에 누락된 부품을 바로 찾습니다. | M | LinePending, ReviewClaim, field_reviews, inspector.md | 교대 기준 결정. 모의 기록으로 개발 |
| C 4 | 접수부터 응답까지 중앙값·95백분위·최대, 바쁨·기한 초과·재시도와 실제 판정 수를 표시합니다. 단일 작업자를 유지하고 동시 입력을 재생합니다. | 라인 담당자가 빠른 재검 응답을 성공한 추론으로 세지 않습니다. | M | ModelTimingView, line_inference, limits.md | 현장 주기와 입력 간격 필요. 실물 없이 시작 |
| D 5 | Windows에서 기존 점검 명령을 묶어 권한·인증서·서비스 시작·재시작·제거·원상복구 결과를 남깁니다. | 설치 담당자가 수동 설정 오류와 복구 실패를 인수 전에 찾습니다. | L | integrations/windows, Windows 설치 안내 | Windows 10/11 x64 시험 환경. 서버 운영체제 결정과 독립 |
| D 6 | 시운전 기록의 통신 방식·버전·응답 대조·미시험 항목을 웹에 읽기 전용으로 표시합니다. 시운전 중에는 운영과 명확히 구별합니다. | 입회자는 모의 통과와 실물 확인을 혼동하지 않습니다. | M | OperationOverview, line_commissioning, commissioning.md | 8개 모의 기록과 오배선 기록 활용. 실물 보류 |
| E 7 | 부품 번호별로 서버 판정·PLC 기록값·통보 확인 시각을 대조합니다. 번호 없음·불일치·지연이면 별도 확인으로 남깁니다. | 추적 담당자가 서버 합격과 실제 라인 재검이 갈린 부품을 찾습니다. | L | DecisionsPanel, decision_records, integrations/gateway, line-connection.md | 모의 수신기로 시작. 실제 수신 확인 기준은 현장 결정 |
| F 8 | 사진 한 장의 밝기·선명도·특징 이탈을 확인해 기준 밖이거나 측정에 실패하면 합격 후보를 재검합니다. 기존 불합격은 유지합니다. | 검사자는 최근 100장이 쌓이기 전의 촬영 오류에도 대응합니다. | L | DriftWatch, drift_measures, 신규 사진별 검사 모듈, drift-watch.md | OpenCV 통계부터 사용. 품목별 정상·이탈 표본 필요 |
| B 9 | 오판정에서 바로 다른 사람에게 확인을 맡기고 원래 이름표와 수정 이유를 보존합니다. 재평가는 별도 결과로 남깁니다. | 이름표 담당자가 모델 오류를 정답 수정으로 덮는 일을 줄입니다. | M | DetectionMistakeGrid, ReviewAssignment, label_quality, labelling-guide.md | 별도 장비·결정 불필요 |
| G 10 | 업그레이드 전후 동일 자료로 판정·보류·사유를 대조합니다. 불합격·재검이 합격으로 바뀌거나 비교가 빠지면 전환을 막습니다. | 관리자가 이력 복구만으로 발견할 수 없는 판정 변화를 찾습니다. | L | BackupCard, deploy/upgrade, 신규 판정 비교 도구, references.md | 이전 판본·고정 사진과 복구용 사본 필요 |

A–G는 서로 다른 파일을 맡습니다. 같은 묶음 안에서는 번호순으로 진행합니다. 1번은 `auto-pass.md:207`의 기존 100% 설정에 시범 기간 고정과 종료 절차를 추가합니다. 3번과 7번은 조회와 대조를 분리합니다. 4번과 8번은 측정과 판정 코드를 분리하고 판정 연결은 통합 때 확인합니다. 공통 라우터·문구 색인·API 생성물·설명서 목차는 개별 작업에서 중복 수정하지 않고 통합 담당자가 한 번에 반영하는 구성을 권합니다.

## 7. 전체 176개 항목 재판정

각 행은 [원표 2장](market-benchmark-claude-2026-12-17.md)의 같은 번호에 결합합니다. 20개 비교 열과 각주는 원표 그대로이며 여기에는 우리 열과 근거만 표시합니다. 경로를 생략한 설명서 파일은 `docs/manual/` 아래에 있습니다. 외부 실행 항목은 해당 프로그램이나 배포 문서로 연결합니다. 줄 번호는 1절의 통합판 기준입니다. 원표와 같은 기능명을 유지했습니다. 굵은 판정은 변경된 항목입니다.

### 7.1 데이터 수집·관리 (1–17)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 1 | 브라우저에서 사진 폴더·파일 올리기 | 동등 | 동등 | `web/src/screens/data/UploadPanel.tsx:12` · `quality.md:34` 3절 | 파일과 폴더를 선택해 올립니다. |
| 2 | COCO 라벨 가져오기 | 동등 | 동등 | `web/src/screens/data/LabelExchange.tsx:66` · `quality.md:167` 3절 | COCO 자료를 미리 봅니다. |
| 3 | YOLO·Pascal VOC·LabelMe 가져오기와 클래스 대응 미리보기 | 동등 | 동등 | `web/src/screens/data/LabelExchange.tsx:66` · `quality.md:167` 3절 | 형식과 불량 종류 대응을 확인한 뒤 적용합니다. |
| 4 | 폴더 이름으로 분류 라벨 붙이기 | 동등 | 동등 | `web/src/screens/data/ClassificationBoard.tsx:206` · `quality.md:34` 3절 | 폴더별 이름표를 정리합니다. |
| 5 | 라벨 내보내기(COCO, YOLO, YOLO-OBB, DOTA, LabelMe) | 앞섬 | 앞섬 | `web/src/screens/data/LabelExchange.tsx:849` · `web/src/domain/exchange.ts:84–85` · `quality.md:184` | 위치 검출에서 다섯 형식을 선택할 수 있으며 그 밖의 내보내기 대상은 COCO와 YOLO입니다. |
| 6 | 중복 사진 찾기 | 동등 | 동등 | `web/src/screens/data/DuplicatePairs.tsx:15` · `quality.md:36` 3절 | 중복 쌍과 이름표 충돌을 대조합니다. |
| 7 | 손상 파일의 사유 표시 | 앞섬 | 앞섬 | `web/src/messages.ts:1021` · `quality.md:35` 3절 | 손상·형식·용량 등 파일별 제외 사유를 읽습니다. |
| 8 | 태그·LOT·카메라·날짜 필터 | 동등 | 동등 | `web/src/screens/data/OrganizeBar.tsx:202` · `data-organize.md:33` 1절 | 촬영 정보 누락도 찾습니다. |
| 9 | CSV로 사진 메타데이터 일괄 입력 | 동등 | 동등 | `web/src/screens/data/InfoCsvPanel.tsx:12` · `data-organize.md:87` 3절 | CSV를 미리 확인합니다. |
| 10 | 데이터셋 스냅샷(학습 시점 고정) | 동등 | 동등 | `web/src/screens/data/SnapshotPanel.tsx:25` · `data-organize.md:109` 4절 | 학습 당시 목록은 고정되고 사용자가 만든 스냅샷은 비교용입니다. |
| 11 | 원본 사진 무결성 검증(해시 대조) | 앞섬 | 앞섬 | `web/src/screens/admin/StoragePanel.tsx:183` · `administrator.md:664` 7절 | 원본을 확인하고 불일치 사유를 점검합니다. |
| 12 | GenICam(GigE·USB3 Vision) 카메라 수집 | 부분 | 부분 | `integrations/collector/sources.py:57` · `line-connection.md:18,66` 1·2절 | GenTL을 통한 GigE·USB3 Vision 수집을 지원하며 실물 카메라는 미확인입니다. |
| 13 | RTSP·ONVIF·UVC 카메라 수집 | 부분 | 부분 | `integrations/collector/sources.py:8,682` · `line-connection.md:18,66` 1·2절 | RTSP·ONVIF 주소 조회·UVC 입력을 지원하며 실물 검증이 남습니다. |
| 14 | 공유 폴더(NAS) 감시 입력 | 동등 | 동등 | `web/src/screens/inspection/WatchStartView.tsx:45` · `administrator.md:396` 3절 | 서버에 마운트하고 관리자가 허용한 경로를 감시합니다. |
| 15 | 사진·결과 보존 기한과 자동 정리 | 동등 | **부분** | `backend/api/v2/inspection_retention.py:21–37` · `administrator.md:765` 7절 | 원표가 자동 정리 범위를 넓게 보았습니다. 출력 사본만 기한을 적용하며 원본과 판정 기록은 계속 보관합니다. |
| 16 | 디스크 사용량 표시 | 동등 | 동등 | `web/src/screens/admin/StoragePanel.tsx:41` · `administrator.md:658` 7절 | 서버 전체와 프로젝트 사용량을 구분합니다. |
| 17 | 공개 예제 프로젝트로 바로 체험 | 동등 | 동등 | `web/src/screens/StartScreen.tsx:76` · `quick-start.md:81` 1절 | 연습 프로젝트에서 시작합니다. |

### 7.2 라벨링 (18–41)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 18 | 박스 편집 | 동등 | 동등 | `web/src/screens/data/DetectionEditor.tsx:90` · `quality.md:49` 3절 | 위치와 크기를 편집합니다. |
| 19 | 회전 박스 편집 | 동등 | 동등 | `web/src/screens/data/RotatedControls.tsx:33` · `quality.md:67` 3절 | 회전과 머리 방향을 표시합니다. |
| 20 | 마스크(붓)·다각형 편집 | 동등 | 동등 | `web/src/screens/data/SegmentationEditor.tsx:85` · `quality.md:111` 3절 | 브러시와 꼭짓점으로 영역을 편집합니다. |
| 21 | 3200% 확대와 픽셀 RGB 값 읽기 | 앞섬 | 앞섬 | `web/src/components/ZoomStage.tsx:134` · `inspector.md:88` 2절 | 원본 좌표와 색 값을 확인하며 확대 한도는 quality.md:52에 나옵니다. |
| 22 | 라벨 중 밝기·대비 보기 조정 | 동등 | 동등 | `web/src/components/ZoomStage.tsx:642` · `quality.md:61` 3절 | 표시만 바꿉니다. |
| 23 | 실행 취소·다시 실행(50단계) | 동등 | 동등 | `web/src/screens/data/EditorFrame.tsx:64` · `quality.md:80` 3절 | 사진별 최근 50단계를 기억합니다. |
| 24 | 유사 영역 찾기(한 개 표시 → 비슷한 곳 제안) | 동등 | **부분** | `web/src/screens/data/LabelDrafts.tsx:260` · `limits.md:18` 2절 | 반복 무늬에 한정되며 비공개 데이터 B에서 다른 사진의 불량을 찾은 비율이 6% 이하였습니다. |
| 25 | 클릭·박스로 윤곽 만들기(SAM 계열) | 부분 | 부분 | `web/src/screens/data/LabelDrafts.tsx:84` · `quality.md:153` 3절 | SAM은 별도 설치하며 없으면 GrabCut을 씁니다. |
| 26 | 학습한 검출 모델로 사전 라벨 | 동등 | 동등 | `web/src/screens/prelabel/PrelabelPanel.tsx:22` · `quality.md:200` 3절 | 저장한 검출 모델로 제안하고 사람이 검수합니다. |
| 27 | 사전 라벨 품질 관문(자체 시험·오검출 한도) | 앞섬 | 앞섬 | `web/src/screens/data/LabelDrafts.tsx:84` · `quality.md:147` 3절 | 초안 자체 시험과 사전 박스의 사진당 오검출 선택(quality.md:201)을 따로 제공합니다. |
| 28 | 문자 프롬프트·영상 언어 모델로 학습 없이 라벨 | 없음 | 없음 | `web/src/screens/data/LabelDrafts.tsx:84` · `quality.md:145` 3절 | 유사 영역과 윤곽 제안에 문자 지시 기반 검출은 없습니다. |
| 29 | 합성 불량 만들기 | 부분 | 부분 | `web/src/screens/data/SyntheticPanel.tsx:23` · `quality.md:215` 3절 | 합성 실험을 열 수 있으나 실제 사진으로 평가해야 합니다. |
| 30 | 라벨할 사진 우선순위(불확실성·불일치·새로움) | 동등 | 동등 | `web/src/screens/data/useLabelOrder.tsx:36` · `data-organize.md:11` 1절 | 추천 순서를 켭니다. 분류와 위치 검출에 적용합니다. |
| 31 | 두 사람 독립(가림) 라벨과 클래스별 일치 점수 | 앞섬 | 앞섬 | `web/src/screens/access/SecondLabel.tsx:34` · `labelling-guide.md:66` 4절 | 먼저 표시한 내용을 가리고 제출 뒤 종류별로 대조합니다. |
| 32 | 라벨 검토(승인·반려) | 동등 | 동등 | `web/src/screens/access/ReviewAssignment.tsx:30` · `labelling-guide.md:70` 4절 | 동의하거나 사유를 남겨 반려합니다. |
| 33 | 라벨 작업 배정과 오늘 할 일 | 동등 | 동등 | `web/src/screens/access/TodayQueue.tsx:69` · `labelling-guide.md:64` 4절 | 다른 사람에게 배정한 확인 작업이 오늘에 보입니다. |
| 34 | 불량 정의서(버전·기준 사진·변경 이력) | 앞섬 | 앞섬 | `web/src/screens/access/DefectBook.tsx:28` · `labelling-guide.md:21` 1절 | 종류별 기준과 기준 사진을 관리합니다. |
| 35 | 의심 라벨 찾기(라벨 품질 점검) | 동등 | **부분** | `web/src/screens/access/LabelQuality.tsx:124` · `labelling-guide.md:98` 4절 | 두 표시의 기준 미달과 중복 충돌은 찾지만 전체 사진에서 잘못된 이름표를 자동 선별하는 절차는 확인되지 않습니다. |
| 36 | 사람별 작업량 | 동등 | 동등 | `web/src/screens/access/LabelQuality.tsx:377` · `labelling-guide.md:100` 4절 | 기간별 작업량을 봅니다. |
| 37 | 동영상 라벨 | 없음 | 없음 | `web/src/screens/data/DataScreen.tsx:59` · `quality.md:30` 3절 | 사진 단위만 확인했습니다. |
| 38 | 키포인트(점) 라벨 | 없음 | 없음 | `web/src/screens/data/DetectionEditor.tsx:90` · `quality.md:49` 3절 | 박스와 독립된 점 이름표는 없습니다. |
| 39 | 촬영 중 바로 라벨(카메라 화면) | 없음 | 없음 | `web/src/screens/data/DataScreen.tsx:59` · `line-connection.md:186` 3절 | 수집과 이름표 편집이 분리됩니다. |
| 40 | 라벨 형식 변환(박스→다각형 등) | 부분 | 부분 | `web/src/screens/data/LabelDrafts.tsx:84` · `quality.md:146` 3절 | 박스로 영역을 시작하는 범위입니다. |
| 41 | 라벨 기준 안내서(촬영·라벨 규칙 문서) | 앞섬 | **동등** | `web/src/messages.help.ts:19` · `labelling-guide.md:35` 2절 | 촬영·이름표 지침을 제공하지만 원표의 Roboflow도 문서가 확인되어 더 엄격하다고 볼 비교 근거가 부족합니다. |

### 7.3 학습 (42–72)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 42 | 한 번 누르는 기본 학습 | 동등 | 동등 | `web/src/screens/TrainScreen.tsx:83` · `quality.md:433` 4절 | 기본 학습이 후보를 비교합니다. |
| 43 | 에폭·배치·학습률·시드 등 고급 설정 | 동등 | 동등 | `web/src/messages.ts:3385` · `glossary.md:74` 서두 | 회차·사진 수·학습률·무작위 시작값을 설정합니다. |
| 44 | 증강 강도·클래스 가중·입력 크기 선택 | 동등 | 동등 | `web/src/messages.ts:3373,3409,3433` · `web/src/screens/train/SettingsView.tsx:727,805` · `quality.md:662` 6절 | 지원 모델에서 입력 크기·사진 변형 강도·종류별 가중치를 설정합니다. |
| 45 | 조기 정지 | 동등 | 동등 | `web/src/messages.ts:3385–3391` · `web/src/domain/training.ts:208` · `quality.md:434` 4절 | 화면에서 개선 없이 기다릴 회차를 정하고 그 기간에 검증이 나아지지 않으면 학습을 멈춥니다. |
| 46 | 모델 후보 자동 탐색 | 부분 | 부분 | `web/src/screens/train/SearchPanel.tsx:55` · `quality.md:662` 6절 | 지정 후보와 예산을 제한해 순차 비교합니다. |
| 47 | 학습 곡선 실시간 표시 | 동등 | 동등 | `web/src/screens/train/TrainingCurves.tsx:103` · `quality.md:445` 4절 | 회차별 손실과 검증 값을 봅니다. |
| 48 | 남은 시간 예측 | 동등 | 동등 | `web/src/screens/TrainScreen.tsx:83` · `quality.md:435` 4절 | 추정 근거와 미정 상태를 구별합니다. |
| 49 | 실패 사유를 사람 말로 안내 | 동등 | 동등 | `web/src/screens/train/StartChecks.tsx:6` · `quality.md:429` 4절 | 준비 실패에 따른 조치를 안내합니다. |
| 50 | 학습 전 데이터 점검 | 동등 | 동등 | `web/src/screens/train/PendingLabelChecks.tsx:6` · `quality.md:430` 4절 | 이름표 충돌과 미확인을 점검합니다. |
| 51 | 이전 모델에서 이어 학습 | 동등 | **부분** | `web/src/screens/train/SettingsView.tsx:385` · `quality.md:421` 4절 | 기본으로 선택될 수 있는 빠른 분류는 이어 학습을 지원하지 않습니다. |
| 52 | GPU 공유와 서버 학습 대기열 | 앞섬 | 앞섬 | `web/src/screens/admin/GpuPanel.tsx:244` · `administrator.md:819` 8절 | 장치별로 작업을 나누고 예약·대기 상태를 표시합니다. |
| 53 | GPU 없이(CPU) 학습 | 부분 | 부분 | `web/src/screens/admin/GpuPanel.tsx:45` · `administrator.md:829` 8절 | CPU 모드에서 GPU 설정은 적용하지 않습니다. |
| 54 | 사전 학습 가중치 해시 검증·관리자 등록·자동 내려받기 금지 | 앞섬 | 앞섬 | `web/src/screens/admin/PretrainedPanel.tsx:32` · `administrator.md:785` 8절 | 승인 대상 해시와 설치 근거를 확인합니다. |
| 55 | 분류 | 동등 | 동등 | `web/src/screens/TrainScreen.tsx:83` · `quality.md:421` 4절 | 양불과 여러 종류를 분류합니다. |
| 56 | 객체 검출 | 동등 | 동등 | `web/src/screens/result/DetectionMistakeGrid.tsx:23` · `quality.md:426` 4절 | 승인된 파일을 사용한 검출을 구분합니다. |
| 57 | 의미 분할 | 동등 | 동등 | `web/src/screens/result/SegmentationReview.tsx:68` · `quality.md:426` 4절 | 마스크 기반 영역을 학습합니다. |
| 58 | 인스턴스 분할 | 없음 | 없음 | `web/src/screens/data/SegmentationEditor.tsx:85` · `quality.md:111` 3절 | 같은 종류의 개체마다 별도 마스크 번호를 주지 않습니다. |
| 59 | 양품만으로 이상 탐지 | 동등 | 동등 | `web/src/screens/result/AnomalyReview.tsx:58` · `limits.md:20` 2절 | 양품 기반 이상 위치를 찾습니다. 현장 합격 허용과 구분합니다. |
| 60 | 이상 탐지 알고리즘 여러 개 선택(PatchCore, PaDiM, FastFlow, STFPM, RD, Dinomaly) | 앞섬 | 앞섬 | `web/src/screens/train/SettingsView.tsx:149,587` · `backend/api/v2/training_options.py:215–229` · `backend/engine/anomalib_recipes.py:38–46` · `quality.md:425` 4절 | 선택 엔진에서 PatchCore 외에 PaDiM·FastFlow·STFPM·RD·Dinomaly를 제공합니다. 학습 가능 여부는 설치한 파일에 따라 달라집니다. |
| 61 | 논리적 이상(배치·구성 이상) 탐지 | 없음 | 없음 | `web/src/screens/result/AnomalyReview.tsx:58` · `limits.md:20` 2절 | 전역 조립 관계를 검증하는 전용 과제를 찾지 못했습니다. |
| 62 | 패치 분류 | 동등 | **부분** | `web/src/screens/result/PatchReview.tsx:38` · `limits.md:21` 2절 | 원본 패치는 실험용이며 위치 근거와 처리 시간 제약으로 사람이 확인합니다. |
| 63 | 회전 박스 검출 | 동등 | **부분** | `web/src/screens/result/OrientedViews.tsx:21` · `limits.md:23` 2절 | 회전 검출은 실험용이며 실제 방향 검증과 임의 방향 정렬이 남았습니다. |
| 64 | 문자 읽기(OCR) | 부분 | 부분 | `web/src/messages.reading.ts:203–234` · `quality.md:133` 3절 · `limits.md:22` 2절 | 고정 영역 모바일 리더의 추가 학습은 별도 설치가 필요하며 내부 시험에서 두 판독기 모두 전량 재검했습니다. |
| 65 | 바코드·2D 코드 읽기 | 없음 | **부분** | `web/src/screens/admin/DecisionsPanel.tsx:454` · `integrations/collector/part_code.py:48` · `line-connection.md:228–240` 3절 | DataMatrix·QR·Code 128을 읽고 부품 번호로 추적합니다. 합성 사진과 모의 수집으로 확인했으며 실물 판독은 미확인입니다. |
| 66 | 사진 복원(초해상·잡음 제거) | 동등 | 동등 | `web/src/screens/enhancement/RestorationResults.tsx:86` · `quality.md:478` 4절 | 원본과 복원 결과를 비교합니다. 검사 성능 개선은 미확인입니다. |
| 67 | 분포 밖(처음 보는 종류) 사진 경고 | 부분 | 부분 | `web/src/messages.ts:2878` · `limits.md:20` 2절 | 이상 영역의 촬영 이상 의심은 사진 단위지만 모든 모델의 새로운 종류를 판별하지는 않습니다. |
| 68 | 현장 사진으로 재학습(사람 확인 후) | 동등 | 동등 | `web/src/screens/field/CandidateReview.tsx:166` · `administrator.md:336` 3절 | 확인한 사진을 후보로 나눕니다. |
| 69 | 라벨 없이 실생산 사진으로 자동 학습 | 없음 | 없음 | `web/src/screens/field/CandidateReview.tsx:166` · `administrator.md:336` 3절 | 이름표 승인 없이 생산 사진을 자동 학습하지 않습니다. |
| 70 | 지식 증류·가지치기로 경량화 | 없음 | 없음 | `web/src/screens/train/SettingsView.tsx:79` · `quality.md:659` 6절 | 후보 시험에서 증류·가지치기를 선택할 수 없습니다. |
| 71 | 학습 GPU 최소 사양 공개 | 동등 | 동등 | `web/src/screens/train/SettingsView.tsx:538` · `docs/deploy.md:81` · `backend/api/v2/training_options.py:563–567` · `limits.md:53` 4절 | 일반 CUDA 학습의 설정별 메모리 예상 사용량 산식과 가용량의 80% 한도를 공개합니다. 원표가 인용한 장치는 처리 시간 측정용이며 전체 모델 공통 최소 사양은 아닙니다. |
| 72 | 장수별 기대 성능 안내(얼마나 모아야 하는지) | 앞섬 | 앞섬 | `web/src/screens/TrainScreen.tsx:284` · `labelling-guide.md:143` 5절 | 장수에 따른 실제 검출·분할 결과와 제약을 안내합니다. |

### 7.4 작은 결함·고해상도 (73–78)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 73 | 검출 타일 학습·추론(크기·겹침 선택) | 동등 | 동등 | `web/src/screens/train/SettingsView.tsx:351` · `capture-guide.md:38` 1절 | 타일 크기와 겹침을 다룹니다. |
| 74 | 이상 탐지 타일·전체+타일 결합 입력 | 앞섬 | 앞섬 | `web/src/screens/train/SettingsView.tsx:391` · `quality.md:425` 4절 | 전체 사진과 타일을 함께 선택합니다. |
| 75 | 큰 사진(25MP 이상) 처리 | 부분 | 부분 | `web/src/screens/train/StartChecks.tsx:71` · `quality.md:431` 4절 | 큰 사진의 조각 수와 시간을 안내하지만 25MP 처리 보장은 없습니다. |
| 76 | 이상 히트맵(픽셀 단위) | 동등 | 동등 | `web/src/screens/result/AnomalyReview.tsx:58` · `quality.md:534` 5절 | 축소한 열지도에 원본 해상도 경계를 겹칩니다. |
| 77 | 작은 결함 검출 정확도 관문(위치 정확도) | 앞섬 | 앞섬 | `web/src/screens/result/DenseReading.tsx:10` · `auto-pass.md:85` 2절 | 찾은 위치 비율과 사전 학습 조건을 확인합니다. 작은 불량을 모두 찾는다는 뜻은 아닙니다. |
| 78 | 촬영 품질 통계(밝기·선명도·크기) 감시 | 앞섬 | 앞섬 | `web/src/screens/operation/DriftWatch.tsx:31` · `drift-watch.md:34` 어떻게 판단하나 | 밝기·대비·선명도와 크기 변화에 따라 조치합니다. |

### 7.5 평가·설명 (79–96)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 79 | 고정 검증·시험 세트 | 동등 | 동등 | `web/src/screens/train/SettingsView.tsx:79` · `quality.md:432` 4절 | 첫 학습 뒤 비율을 잠그며 기본 검출·분할은 시험 없이 검증만 둡니다. |
| 80 | 혼동 행렬 | 동등 | 동등 | `web/src/components/ScoreBlock.tsx:32` · `quality.md:561` 5절 | 정답과 판정의 교차표입니다. |
| 81 | 혼동 행렬 칸을 누르면 해당 사진 | 동등 | 동등 | `web/src/components/ScoreBlock.tsx:61` · `quality.md:629` 5절 | 연결 가능한 칸을 열어 사진을 봅니다. |
| 82 | 점수 분포 그림 | 동등 | 동등 | `web/src/screens/result/ThresholdPreview.tsx:48` · `quality.md:621` 5절 | 확신도 구간별 장수를 표시합니다. |
| 83 | 기준값(임계값) 변경 효과 미리보기 | 동등 | 동등 | `web/src/screens/result/ThresholdPreview.tsx:48` · `quality.md:620` 5절 | 보류 중과 허용 가정을 구분합니다. |
| 84 | 틀린 사진 모아 보기 | 동등 | 동등 | `web/src/screens/result/DetectionMistakeGrid.tsx:23` · `quality.md:570` 5절 | 놓친 위치와 잘못 검출한 위치를 따로 봅니다. |
| 85 | 분류 판단 근거 그림(CAM) | 동등 | 동등 | `web/src/screens/inspection/ReviewMode.tsx:390` · `where-the-model-looked.md:41` 3절 | 빠른 분류까지 근거 표시를 넓혔지만 분류 근거 그림 자체는 MVTec 등에도 있습니다. |
| 86 | 모델 2–5개 나란히 비교 | 동등 | 동등 | `web/src/screens/train/ComparisonView.tsx:29` · `quality.md:665` 6절 | 같은 비교 묶음에서 2~5개를 고릅니다. |
| 87 | 현재 라벨로 다시 평가 | 동등 | 동등 | `web/src/screens/result/ResultScreen.tsx:43` · `quick-start.md:135` 4절 | 원래 기록을 보존하고 다시 평가합니다. |
| 88 | 사진당 처리 시간 측정 | 동등 | 동등 | `web/src/screens/train/ModelTimingView.tsx:16` · `quality.md:446` 4절 | 준비 판정을 뺀 중앙값·95백분위를 잽니다. |
| 89 | 장치별 처리 시간 측정(배포 대상) | 부분 | 부분 | `web/src/messages.timing.ts:62` · `quality.md:448` 4절 | 서버 장치 기준이며 다른 장치에서는 다시 재야 합니다. |
| 90 | 평가 보고서 내보내기 | 동등 | 동등 | `web/src/screens/result/ReportButton.tsx:35` · `reports.md:20` 1절 | 여러 형식으로 내보내며 PDF는 인쇄 방식입니다. |
| 91 | 학습 재현 정보(시드·사진 목록) 기록 | 동등 | 동등 | `web/src/screens/result/ModelRecord.tsx:130` · `data-organize.md:109` 4절 | 학습 자료와 기록 설정을 대조합니다(무작위 시작값은 glossary.md:75). |
| 92 | 미검 비용 기준(목표 놓침률)으로 기준값 정하기 | 앞섬 | 앞섬 | `web/src/screens/operation/CriterionEditor.tsx:25` · `auto-pass.md:133` 2절 | 목표 상한과 첫날 보정으로 합격을 제한합니다. 비용을 금액으로 환산하지 않습니다. |
| 93 | 생성형 AI의 결과 설명 | 부분 | 부분 | `web/src/assistant/RunTimeline.tsx:108` · `limits.md:26` 2절 | 설명 경로는 있으나 실제 공급자 결과는 미확인입니다. |
| 94 | 클래스별 지표(정밀도·재현율) | 동등 | 동등 | `web/src/screens/result/SegmentationReview.tsx:427–464` · `web/src/messages.trainingCurves.ts:35–46` · `quality.md:540` 5절 | 종류별 찾음·놓침·오검출 수로 두 비율을 계산할 수 있고 학습 곡선에 지표 해설이 있습니다. 모든 결과표에서 두 비율을 직접 표시하지는 않습니다. |
| 95 | 검출 위치 정확도(mAP·IoU) | 동등 | 동등 | `web/src/messages.trainingCurves.ts:37–51` · `backend/api/v2/training_curves.py:41–42` · `quality.md:533` 5절 | 검출의 박스 겹침 기준과 mAP50·mAP50–95를 구분하고 기록된 검증 지표를 표시합니다. |
| 96 | 검증 결과의 판단 기준 안내(언제 써도 되는가) | 동등 | 동등 | `web/src/screens/result/DenseReading.tsx:10` · `quality.md:529` 5절 | 사용 제한과 다시 학습할 조건을 안내합니다. |

### 7.6 판정·검사 운영 (97–120)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 97 | 운영 모델 지정(사유 필수·경고) | 앞섬 | 앞섬 | `web/src/screens/operation/DesignateDialog.tsx:44` · `administrator.md:379` 3절 | 불량 수와 변경 영향을 확인하고 경고 대상은 사유를 남깁니다. |
| 98 | 운영 모델 지정 이력·되돌리기 | 앞섬 | **동등** | `web/src/screens/operation/DesignationHistory.tsx:21` · `administrator.md:381` 3절 | 되돌리기는 Roboflow 등에도 있으며 이 항목 자체에서 더 강한 복구 보장은 확인되지 않습니다. |
| 99 | 순차 통계 자동 합격 관문(독립 불량 부품 97개 무놓침) | 앞섬 | 앞섬 | `web/src/screens/result/PassEvidence.tsx:120` · `limits.md:10` 1절 | 기본 목표에서 무놓침 97개는 현장 조건의 최초 충족점이며 저장 평가도 필요합니다. |
| 100 | 자동 합격분 무작위 5% 표본 감사 | 앞섬 | 앞섬 | `web/src/screens/operation/PassSettings.tsx:8` · `limits.md:11` 1절 | 표본 확인 기한을 넘기면 다시 보류합니다. |
| 101 | 재검 대기열과 검사 작업자 화면 | 동등 | 동등 | `web/src/screens/inspection/ReviewMode.tsx:532` · `inspector.md:36` 1절 | 확인 중 반복 키 입력을 막습니다. |
| 102 | 확인 작업 맡기(30분 자동 해제) | 앞섬 | 앞섬 | `web/src/screens/inspection/ReviewClaim.tsx:4` · `inspector.md:13` 1절 | 맡은 확인의 해제 시간을 둡니다. |
| 103 | 검사 판정 두 사람 확인 | 앞섬 | 앞섬 | `web/src/screens/access/SecondInspectionCheck.tsx:23` · `inspector.md:20` 1절 | 다른 사람의 확인 전에는 합격을 확정하지 않습니다. |
| 104 | 첫날 기준값 보정과 되돌리기 | 앞섬 | 앞섬 | `web/src/screens/operation/CalibrationPanel.tsx:35` · `auto-pass.md:218` 6절 | 첫날 설정과 되돌리기를 제공합니다. |
| 105 | 자동 불합격 정지(이상 시 사람에게) | 동등 | 동등 | `web/src/screens/operation/RejectSafetyNotice.tsx:49` · `auto-pass.md:218` 6절 | 자동 불합격을 중지하고 사람이 확인합니다. |
| 106 | 판정 분배 예측(자동·재검 비율) | 앞섬 | 앞섬 | `web/src/screens/result/RoutingForecast.tsx:26` · `auto-pass.md:248` 6절 | 허용 전후 재검과 표본 확인을 예상합니다. |
| 107 | 폴더 일괄 검사 | 동등 | 동등 | `web/src/screens/inspection/StartView.tsx:50` · `administrator.md:395` 3절 | 등록 폴더를 검사합니다. 한 번 처리하는 기능은 라인 동시 수와 무관합니다. |
| 108 | 검사 영역·제외 영역 지정과 이력 | 동등 | 동등 | `web/src/screens/data/RegionSetup.tsx:77` · `quality.md:415` 3절 | 포함·제외 범위와 적용 판을 기록합니다. |
| 109 | 판정별 사진 사본 출력 | 동등 | 동등 | `web/src/screens/inspection/StartView.tsx:50` · `administrator.md:397` 3절 | 판정별 사본 위치를 설정합니다. |
| 110 | 운영 추이(수율·불량 파레토·재검률) | 동등 | 동등 | `web/src/screens/operation/TrendsScreen.tsx:59` · `administrator.md:298` 3절 | 기간별 수율·재검과 불량 구성을 확인합니다. |
| 111 | 변화 감지(재검률·판정 뒤집힘·사진 통계) | 앞섬 | 앞섬 | `web/src/screens/operation/DriftWatch.tsx:31` · `drift-watch.md:33` 어떻게 판단하나 | 점수 분포와 촬영 통계가 달라지면 보류할 수 있습니다. 기존에도 최고 등급이었습니다. |
| 112 | 현장 판정 사진을 라벨 후보로 보내기 | 동등 | 동등 | `web/src/screens/field/CandidateReview.tsx:166` · `administrator.md:336` 3절 | 평가용을 빼고 이름표 후보로 보냅니다. |
| 113 | 고정 평가 사진(최대 500장)으로 후보 모델 비교 | 앞섬 | 앞섬 | `web/src/screens/field/FieldComparisonResult.tsx:13` · `administrator.md:342` 3절 | 고정 사진 최대 500장으로 비교합니다. |
| 114 | 메일 알림 | 동등 | 동등 | `web/src/screens/admin/AlertMailPanel.tsx:27` · `administrator.md:601` 5절 | 메일 수신 조건을 설정합니다. |
| 115 | 웹훅(HMAC 서명) | 동등 | 동등 | `web/src/screens/admin/WebhookPanel.tsx:23` · `administrator.md:583` 5절 | 서명 검증과 재전송을 지원합니다. |
| 116 | 판정 결정 기록 CSV·JSONL | 동등 | 동등 | `web/src/screens/admin/DecisionsPanel.tsx:165` · `administrator.md:552` 5절 | 검색 결과를 두 형식으로 내보냅니다. |
| 117 | 판정 사유 표시 | 동등 | 동등 | `web/src/screens/admin/DecisionsPanel.tsx:33` · `administrator.md:542` 5절 | 판정과 사유를 추적합니다. |
| 118 | 품종(레시피) 전환 | 부분 | 부분 | `web/src/screens/StartScreen.tsx:76` · `quick-start.md:53` 1절 | 프로젝트를 따로 골라야 하며 라인 품종 신호로 전환하지 않습니다. |
| 119 | 여러 공장·라인 중앙 관리 | 없음 | 없음 | `web/src/screens/operation/OperationOverview.tsx:91` · `administrator.md:230` 3절 | 현황은 프로젝트 단위입니다. |
| 120 | 판정 결과로 설비 작업 지시 생성 | 없음 | 없음 | `web/src/screens/admin/WebhookPanel.tsx:23` · `administrator.md:584` 5절 | 통보 후 작업 지시 생성은 확인되지 않습니다. |

### 7.7 라인 연동·배포 (121–143)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 121 | HTTP 추론 API | 동등 | **부분** | `web/src/screens/admin/LineKeysPanel.tsx:850` · `line-connection.md:363` 6절 | HTTP 호출은 가능하나 서버 한 장 제한으로 동시 요청은 즉시 재검되어 여러 출처의 정상 처리에 큰 제약이 있습니다. |
| 122 | 중복 요청 방지 키(Idempotency-Key) | 앞섬 | 앞섬 | `web/src/messages.line.ts:840` · `line-connection.md:455` 6절 | 같은 키로 재요청하면 현재 판정을 확인하며 보류 중 합격 재전송을 거부합니다. |
| 123 | 라인 전용 API 키 발급·회수 | 동등 | 동등 | `web/src/screens/admin/LineKeysPanel.tsx:36` · `administrator.md:472` 4절 | 장비별 키를 발급·회수합니다. |
| 124 | Python SDK | 동등 | 동등 | `integrations/python/modu_line/__init__.py:79–85` · `integrations/README.md:7,37` · `line-connection.md:464` 6절 | 설치형 SDK로 파일·바이트 요청을 보내며 응답의 부품 번호를 대조합니다. |
| 125 | C/C++ 연동 | 부분 | 부분 | `integrations/cpp/inspect.cpp` · `integrations/README.md:10,21` | libcurl 기반 C++17 단일 사진 호출 예제이며 내장 판정 라이브러리는 없습니다. |
| 126 | C#·.NET 연동 | 부분 | 부분 | `integrations/dotnet/Modu.Line/Client.cs` · `integrations/README.md:8–9,20` | .NET 8 라이브러리와 검사 프로그램이 있습니다. 이번 대조에서 빌드·실행은 미확인입니다. |
| 127 | Modbus TCP | 부분 | 부분 | `integrations/gateway/protocols.py:76–88` · `line-connection.md:17` 1절 | Modbus TCP의 서버와 클라이언트 모드를 모의 설비에서 확인했습니다. |
| 128 | OPC UA(서명·암호화 포함) | 부분 | 부분 | `integrations/gateway/protocols.py:104` · `line-connection.md:423–428` 6절 | 서명·암호화 선택을 지원하고 모의 장치와 시험한 범위입니다. |
| 129 | 미쓰비시 MELSEC MC 3E | 부분 | 부분 | `integrations/gateway/melsec.py:249` · `line-connection.md:17,418` 1·6절 | MC 3E 바이너리와 ASCII 모두 모의 장치로 확인했습니다. |
| 130 | LS XGT FEnet | 부분 | 부분 | `integrations/gateway/xgt.py:193` · `line-connection.md:419` 6절 | XGT FEnet 연결 절차와 모의 장치 예행 기록이 있습니다. |
| 131 | EtherNet/IP(명시·암시 메시지) | 부분 | 부분 | `integrations/gateway/enip.py:253` · `integrations/gateway/enip_io.py:134` · `line-connection.md:17` 1절 | 명시적 메시지와 암시적 입출력을 모의 설비에서 확인했습니다. |
| 132 | PROFINET | 없음 | 없음 | `web/src/screens/admin/LineKeysPanel.tsx:734` · `line-connection.md:17` 1절 | PROFINET 장치 등록이 없습니다. |
| 133 | Siemens S7 | 없음 | 없음 | `web/src/screens/admin/LineKeysPanel.tsx:734` · `line-connection.md:17` 1절 | S7 주소 설정이 없습니다. |
| 134 | MQTT | 없음 | **부분** | `integrations/gateway/mqtt_output.py:84,106` · `line-connection.md:286–308` 4절 · `web/src/messages.help.ts:22` | TLS와 QoS 1 발행 및 재전송이 추가됐습니다. 시운전 주제로 대조했고 실제 MES 수신은 미확인입니다. |
| 135 | 디지털 I/O·하드웨어 트리거·엔코더 | 없음 | **부분** | `integrations/collector/sources.py:380–385` · `line-connection.md:19,214–216` 1·3절 · `web/src/messages.help.ts:22` | 원표에서 빠진 카메라 하드웨어 트리거를 인정합니다. 범용 디지털 입출력과 엔코더는 확인하지 못했습니다. |
| 136 | 연결 실패·시간 초과 시 재검으로 안전 처리 | 앞섬 | **부분** | `web/src/messages.line.ts:887` · `line-connection.md:8` 서두 | 호출 예와 모의 장치에서 재검을 확인하는 범위이며 물리 배출까지 검증하지 못했습니다. |
| 137 | 서버 없이 장치에서 판정하는 모델 꾸러미 | 동등 | 동등 | `web/src/screens/result/PackageScreen.tsx:37` · `administrator.md:361` 3절 | 서버 없이 판정하며 합격 후보는 항상 재검합니다. |
| 138 | TensorRT·OpenVINO 가속과 판정 동등성 확인 | 앞섬 | **부분** | `web/src/screens/operation/AccelerationInstall.tsx:13` · `administrator.md:458` 3절 | 동등성 비교는 엄격하나 별도 관리자 설치가 필요하며 확인 범위도 평가 사진에 한정됩니다. |
| 139 | INT8 양자화 | 없음 | 없음 | `web/src/screens/operation/AccelerationScreen.tsx:43` · `administrator.md:453` 3절 | INT8 변환·보정은 제공하지 않습니다. |
| 140 | Jetson·ARM 엣지 장치 | 부분 | 부분 | `integrations/README.md:44` · `web/src/screens/result/PackageScreen.tsx:37` · `administrator.md:357` 3절 | 장치용 ONNX Runtime과 패키지 실행 절차가 있으며 ARM·Jetson 실기는 미확인입니다. |
| 141 | NPU·임베디드 가속기 | 없음 | 없음 | `web/src/screens/operation/AccelerationScreen.tsx:43` · `administrator.md:458` 3절 | NPU 대상이 없습니다. |
| 142 | 카메라 내 학습·추론(스마트 카메라) | 없음 | 없음 | `web/src/screens/result/PackageScreen.tsx:37` · `line-connection.md:6` 서두 | 카메라가 직접 학습·판정하지 않습니다. |
| 143 | 장치 원격 배포·정비 시간대 | 없음 | 없음 | `web/src/screens/result/PackageScreen.tsx:37` · `quality.md:423` 4절 | 내려받은 파일을 원격 갱신하지 않습니다. |

### 7.8 규칙 기반 도구·파이프라인 (144–147)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 144 | 측정·에지·패턴 정합 등 규칙 도구 | 없음 | 없음 | `web/src/screens/data/RegionSetup.tsx:77` · `quality.md:398` 3절 | 영역 지정 외에 기하 측정 도구가 없습니다. |
| 145 | 여러 도구·모델을 잇는 흐름도 | 없음 | 없음 | `web/src/screens/operation/OperationScreen.tsx:68` · `administrator.md:230` 3절 | 사용자가 처리 흐름을 조립하는 화면이 없습니다. |
| 146 | 한 사진의 ROI마다 다른 모델 | 없음 | 없음 | `web/src/screens/data/RegionSetup.tsx:77` · `quality.md:415` 3절 | 영역별로 여러 모델을 배정하지 않습니다. |
| 147 | 위치 보정(정렬) 후 검사 | 없음 | 없음 | `web/src/screens/result/OrientedViews.tsx:21` · `limits.md:23` 2절 | 검출 뒤 잘라내기는 검사 전 정렬과 다릅니다. |

### 7.9 감사·보고·규제 (148–155)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 148 | 접근·변경 이력(기준·정의서·지정·키) | 부분 | 부분 | `web/src/screens/operation/DesignationHistory.tsx:21` · `auto-pass.md:133` 2절 | 기준 변경·지정 등을 따로 기록합니다. |
| 149 | 모델·검사 보고서(HTML·XLSX·인쇄 PDF·CSV) | 동등 | 동등 | `web/src/screens/result/ReportButton.tsx:35` · `reports.md:20` 1절 | 모델과 검사 보고서를 만듭니다. |
| 150 | 보고서 서명란 | 부분 | 부분 | `web/src/screens/result/ReportButton.tsx:35` · `reports.md:90` 3절 | 인쇄 서명란까지 제공합니다. |
| 151 | 전자 서명·21 CFR Part 11·Annex 11 대응 | 없음 | 없음 | `web/src/screens/result/ReportButton.tsx:35` · `reports.md:98` 4절 | 전자 서명과 규제 검증 근거가 없습니다. |
| 152 | 감사·리콜용 판정 사진 추적 | 동등 | 동등 | `web/src/screens/admin/DecisionsPanel.tsx:530` · `reports.md:28` 1절 | 부품 번호로 찾고 판정 번호와 사진 해시를 대조합니다. |
| 153 | 감사 로그 외부 보안 관제(SIEM) 연계 | 없음 | 없음 | `web/src/screens/admin/WebhookPanel.tsx:23` · `administrator.md:584` 5절 | 판정 통보는 전체 감사 로그 송신을 대신할 수 없습니다. |
| 154 | 보안 인증(SOC 2, ISO 27001) | 없음 | 없음 | `web/src/screens/admin/AdminSummary.tsx:35` · `administrator.md:629` 6절 | 인증 근거를 찾지 못했습니다. |
| 155 | 구성 요소 사용권 고지·SBOM | 부분 | 부분 | `web/src/screens/admin/PretrainedPanel.tsx:32` · `administrator.md:785` 8절 | 승인 파일의 사용 조건은 확인할 수 있으나 전체 구성 요소 명세 배포는 미확인입니다. |

### 7.10 사용자·보안 (156–163)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 156 | 여러 사람이 한 서버에서 동시에 작업 | 앞섬 | **동등** | `web/src/screens/access/ReviewAssignment.tsx:30` · `labelling-guide.md:64` 4절 | 동시 협업은 LandingLens·Roboflow·Superb AI·IBM MVI에도 있고 더 엄격한 비교 조건이 없습니다. |
| 157 | 역할 7종(관리자·소유자·담당자·팀원·라벨러·검사자·보기) | 앞섬 | **동등** | `web/src/screens/access/ProjectSettings.tsx:81` · `administrator.md:173` 1절 | 역할 구분은 명확하지만 소유자는 별도 제한 역할에 따르며 역할 수만으로 경쟁 제품보다 엄격하다고 판단하기 어렵습니다. |
| 158 | 프로젝트별 접근 제한 | 동등 | 동등 | `web/src/screens/access/ProjectSettings.tsx:81` · `administrator.md:147` 1절 | 프로젝트별로 기본 역할과 사람별 권한을 정합니다. |
| 159 | 사내 계정 로그인(OIDC) | 동등 | 동등 | `web/src/screens/SignIn.tsx:17` · `references.md:77` 사내 계정 로그인 설정 | 사내 계정으로 로그인합니다. |
| 160 | SAML·AD 동기화 | 없음 | 없음 | `web/src/screens/SignIn.tsx:17` · `references.md:77` 사내 계정 로그인 설정 | SAML·AD 동기화는 확인되지 않습니다. |
| 161 | 2단계 인증(MFA) | 없음 | 없음 | `web/src/screens/AccountSecurity.tsx:21` · `administrator.md:24` 1절 | 자체 2단계 인증 등록이 없습니다. |
| 162 | 비밀번호 정책(12자 이상)·잠금·세션 만료 | 동등 | 동등 | `web/src/screens/AccountSecurity.tsx:21` · `administrator.md:24` 1절 | 암호 조건과 접속 제한·세션 만료를 둡니다(references.md:68). |
| 163 | 접속 IP 허용 목록 | 없음 | 없음 | `web/src/screens/admin/AdminScreen.tsx:125` · `administrator.md:3` 1절 | 접속 대역을 관리하는 화면이 없습니다. |

### 7.11 설치·사용권·지원 (164–176)

| 번호 | 기능 | 12월 17일 | 12월 21일 | 실행 경로와 설명서 | 판단 근거 |
|---:|---|---|---|---|---|
| 164 | 자체 서버 설치(공장 안) | 동등 | 동등 | `README.md:62–79` · `references.md:9` 서버 설치와 운영 | 사내 Ubuntu 서버에 설치하고 브라우저로 사용하는 절차가 있습니다. |
| 165 | 인터넷 없는(폐쇄망) 설치 | 부분 | 부분 | `references.md:42` 서버 설치와 운영 · `docs/rebuild/offline-delivery.md:98–102` · `docs/STATUS.md:63` | 내부망 설치 기록이 있으며 외부 전달용 묶음 승인은 보류 중입니다. |
| 166 | Windows 설치 | 없음 | **부분** | `integrations/windows/install.ps1:135,164` · `line-connection.md:25–56` 2절 · `web/src/messages.help.ts:22` | Windows 10/11 x64 라인 PC용 서비스 설치가 추가됐습니다. 실기 미확인이고 서버 설치는 Linux 대상입니다. |
| 167 | Docker 배포 | 부분 | 부분 | `deploy/offline/compose.yaml:1–6` · `docs/rebuild/offline-delivery.md:131` · `docs/STATUS.md:63` | Compose 설정 확인과 OCI 내보내기 기록이 있고 외부 배포는 보류 중입니다. |
| 168 | 예약 백업 | 동등 | 동등 | `references.md:138–144` 예약 백업 타이머 · `web/src/screens/admin/BackupCard.tsx:82` | 서버에서 예약을 등록하고 화면에서 마지막 성공과 다음 실행 시각을 확인합니다. |
| 169 | 다른 서버·경로로 복원 | 동등 | 동등 | `administrator.md:728` 7절 · `web/src/screens/admin/BackupCard.tsx:105` | 같은 버전을 준비한 새 서버나 다른 경로로 복원하고 복원 결과를 대조합니다. |
| 170 | 업그레이드 사전 점검·실패 시 되돌림 | 동등 | 동등 | `deploy/upgrade:63–72` · `docs/deploy.md:506–512` · `references.md:152` 백업과 복구 및 업그레이드 | 사전 점검과 백업을 거치며 실패하면 중지한 상태에서 관리자가 이전 버전과 데이터를 함께 복구합니다. |
| 171 | 업그레이드 뒤 기존 모델 계속 사용 | 부분 | 부분 | `web/src/screens/operation/UpgradeNotices.tsx:13` · `administrator.md:417` 3절 | 검사 코드가 바뀌면 기존 사람 판정을 다시 확인합니다. |
| 172 | 동글 없이 사용(사용권 장치 불필요) | 앞섬 | 앞섬 | `LICENSE:5–9` · `README.md:64–79,251` | 프로젝트 코드를 MIT 조건으로 제공하며 설치·사용에 동글이 필요하지 않습니다. |
| 173 | 가격 공개 | 앞섬 | 앞섬 | `LICENSE:5–9` · `README.md:251` | 프로젝트 코드의 사용료가 없음을 공개합니다. 설치와 현장 지원의 비용은 이 판단에 포함하지 않았습니다. |
| 174 | 소스 공개 | 앞섬 | 앞섬 | `README.md:11–14,66–69,251` · `LICENSE:5–9` | 공개 저장소의 프로젝트 코드를 받고 수정·재배포할 수 있습니다. 외부 구성 요소의 조건은 구분합니다. |
| 175 | 화면 언어 | 부분 | 부분 | `web/src/messages.ts:1` · `glossary.md:44` 서두 | 한국어 화면이며 언어 선택은 없습니다. |
| 176 | 제품 안 설명서(F1)·AI 도우미(승인 카드) | 앞섬 | **부분** | `web/src/assistant/RunTimeline.tsx:824` · `quality.md:238` 3절 | 도움말과 승인 카드는 있지만 실제 공급자와의 왕복과 자유 요청 품질이 미확인입니다. |

## 8. 비교 제품 공식 자료 확인 기록

**2026년 12월 18일부터 21일 열람 시점까지 원표의 비교 제품 열을 수정할 공식 발표를 찾지 못했습니다.** 제품명과 일반적인 발표·업데이트 용어를 사용하고 검색 범위를 공식 도메인으로 한정했습니다. 아래 두 제품씩 기간 검색 10회, MVTec·Roboflow·LandingLens·Hikrobot·Superb AI의 12월 발표 보완 검색 5회로 총 15회입니다. 자료 게시일이 없는 기능 소개나 검색 수집일을 새 발표로 세지 않았습니다. 가입·파일 다운로드·업체 접촉은 하지 않았습니다.

| 검색 묶음 | 공식 자료 주소 | 각 주소 열람·시도일 | 확인 범위 |
|---:|---|---|---|
| 1 | [Cognex VPDL·OneVision](https://support.cognex.com/en/resources/release-notes/cognexdeeplearningreleasenotes/english/bxFsISH7R2qqy9NAeS8hDQ) · [MVTec DLT·HALCON·MERLIC](https://www.mvtec.com/press/page/1) | 2026-12-21 | Cognex 배포일 3월 26일, MVTec 보도 자료 |
| 2 | [Keyence VS](https://www.keyence.com/products/vision/vision-sys/) · [Omron FH](https://www.ia.omron.com/products/family/3210/feature.html) | 2026-12-21 | 제품 기능 페이지 |
| 3 | [Neurocle](https://www.neuro-cle.com/en/product/neuro-t) · [SAIGE VISION](https://saige.ai/solution/saige-vision/) | 2026-12-21 | 공식 제품 안내 |
| 4 | [라온피플 NAVI AI PRO](https://laonpeople.com/en/) · [LandingLens](https://landinglens.docs.landing.ai/) | 2026-12-21 | 공식 소식과 문서 첫 화면 |
| 5 | [Intel Geti](https://www.intel.com/content/www/us/en/developer/tools/tiber/edge-platform/overview.html) · [Zebra Aurora](https://www.zebra.com/us/en/about-zebra/newsroom/press-releases/2024/zebra-technologies-adds-new-deep-learning-tools-to-aurora-machine-vision-software.html) | 2026-12-21 | Intel 플랫폼 소개. Zebra 기존 보도 자료는 열람 오류로 본문 미확인 |
| 6 | [Teledyne Astrocyte](https://www.teledynevisionsolutions.com/products/astrocyte-ai/) · [Hikrobot VisionMaster](https://www.hikrobotics.com/en/machinevision/visionmaster/) | 2026-12-21 | 제품 페이지. 신규 발표일 확인 불가 |
| 7 | [SmartMore ViMo](https://global.smartmore.com/smore-vimo.html) · [Siemens Inspekto](https://www.siemens.com/de-ch/company/artificial-intelligence/industrial-ai/inspekto-ai-inspection/) | 2026-12-21 | 제품 소개 |
| 8 | [Elementary·Rockwell VisionAI](https://www.elementaryml.com/categories/news) · [Roboflow](https://blog.roboflow.com/roboflow-labs-launch/) | 2026-12-21 | Elementary 뉴스와 Roboflow 9월 30일 발표 |
| 9 | [Overview.ai](https://www.overview.ai/news/) · [Superb AI](https://superb-ai.com/en) | 2026-12-21 | Overview.ai 뉴스와 Superb AI 제품 소식 |
| 10 | [Maddox AI](https://www.maddox.ai) · [IBM MVI](https://www.ibm.com/products/maximo/visual-inspection) | 2026-12-21 | 공식 홈페이지와 제품 안내 |

공식 사이트 일부는 검색 결과가 비었거나 오래된 수집본만 제공했습니다. 특히 Zebra는 기간 검색에서도 관련 발표를 확인하지 못했습니다. 이번 결론은 공개 자료에서 확인할 수 있는 변경이 없었다는 범위에 한정합니다.
