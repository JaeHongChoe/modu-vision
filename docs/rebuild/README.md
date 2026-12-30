# 팀 서버 설계와 확인 기록

현재 범위는 [제품 상태](../STATUS.md), 실제 실행 절차는 [운영 안내](../deploy.md), 구현 진입점은 [코드 안내](../CODE_GUIDE.md)에서 확인하십시오. 날짜가 있는 기록은 당시 조건과 결과를 보존하기 위해 사후에 고치지 않습니다.

## 현재 동작을 정하는 계약과 설계

한 문서의 다른 절에 있는 후보안과 과거 측정값은 아래에 적은 결정과 구분합니다.

- [팀 인증](auth.md) — 로그인 세션, 쓰기 요청의 출처와 위조 방지 값, 팀 서버가 공개하는 경로의 경계를 정합니다.
- [도우미 연결](assistant-server.md) — 로그인한 사용자의 작업 요청과 공급자 설정, 승인 절차를 구분합니다.
- [도우미 적용 범위](assistant-coverage.md) — 각 API 작업을 어떻게 처리할지 코드에서 생성한 표입니다.
- [학습 자료 고정](model-manifests.md) — 학습 당시 결과와 현재 이름표로 다시 평가한 결과를 분리합니다.
- [스마트 라벨링](smart-label.md) — 점과 박스로 마스크 초안을 만들고 사람이 검토합니다.
- [현장 확인](field-evidence.md) — 지정 모델과 합격선을 한 쌍으로 보고 독립 부품 묶음으로 근거를 모읍니다.
- [재검 이유 안내](design-recheck-guidance-2026-12-22.md) — 사유에 따라 사람이 확인할 일과 필요한 근거를 나눕니다.
- [저장값 판독](stored-values-2026-12-26.md) — 해석할 수 없는 판정과 항목을 읽을 때의 보수적인 처리 기준을 설명합니다.
- [라인 게이트웨이](line-gateway.md) — 사진과 부품 번호를 보내고 PLC와 결과를 주고받는 순서를 정의합니다.
- [라인 응답 제한](line-no-pass-2026-12-22.md) — 촬영 근거가 없는 합격 후보를 재검으로 바꾸고 PLC에 합격을 내보내지 않습니다.
- [동시 라인 요청](line-concurrency-design-2026-12-22.md) — 겹친 요청은 대기열에 넣지 않고 재검으로 답합니다.
- [Windows 라인 PC](line-windows.md) — Windows 서비스의 저장 위치와 파일 접근 조건을 정합니다.
- [경로 변경 복원](team-relocation.md) — 다른 위치에 복원한 뒤 프로젝트와 파일을 찾는 기준을 정합니다.
- [오프라인 전달](offline-delivery.md) — 묶음 준비, 무결성 확인, 현장 설치와 인수 절차를 나눕니다.
- [라이선스 결정 사항](licence-decisions.md) — 배포 전에 별도 결정을 받아야 하는 구성 요소를 구분합니다.

## 주제별 기록

- **초기 API와 화면** — [분류 요청](api-v2.md), [첫 학습과 판정](api-journey.md), [브라우저 연결](web-http-adapter.md), [운영 화면 구상](operations-phase-design.md)
- **첫 사용과 화면 점검** — [첫 사용 이틀](first-user-walk-2-2026-12-29.md), [첫 사용 점검 뒤 화면 수정](second-walk-repairs-2026-12-29.md), [저장 응답과 알림](saved-notices-2026-12-29.md), [Windows 브라우저](windows-browser-2026-12-29.md)
- **사진과 이름표** — [다음에 이름표를 붙일 사진 선택](label-queue.md), [이름표 가져오기·내보내기 형식](label-format-audit-2026-12-19.md), [이름표 수정](photo-label-repairs-2026-12-29.md), [삭제·변경 전 값 대조](data-write-repairs-2026-12-29.md)
- **학습과 모델 교체** — [고급 학습과 모델 비교](training-options.md), [학습 전 메모리 점검](training-memory-2026-12-27.md), [두 모델이 학습하지 않은 사진 비교](compare-unseen-photos-2026-12-29.md), [박스·영역 비교](compare-unseen-boxes-2026-12-29.md), [문자 읽기·모델 비교·사진 복원과 패키지 수정](model-page-repairs-2026-12-29.md)
- **성능과 오판정** — [실사진 분류](quality-real-data.md), [검출·분할](detection-segmentation-quality.md), [양품 참조 이상 탐지](anomaly-real-data.md), [VisA 품목별 독립 시험](public-inspection-results.md)
- **선택 기능** — [문자 읽기](ocr.md), [회전 검출](oriented-detection.md), [원본 패치](patch-classification.md), [화질 개선](image-enhancement.md), [합성 불량](synthetic-defects.md)
- **운영과 기록** — [서버 시작 시 판정 기록의 표본 집계 대조](start-count-2026-12-29.md), [전체 부품 집계 후 시작 시간](start-with-complete-counts-2026-12-29.md), [라인 판정 기록 유실](lost-ledger-2026-12-27.md), [조회표 채우기](index-fill-2026-12-27.md), [대량 조회](scale-pages-2026-12-29.md), [재검 목록](queue-at-scale-2026-12-29.md), [판정 기록의 크기와 메모리](record-size-2026-12-30.md), [평가표 작업](evaluation-sheet-job-2026-12-29.md), [검사·운영·관리 화면 수정](operation-page-repairs-2026-12-29.md)
- **설비 연결과 시운전** — [모의 장치](line-connection-2026-12-14.md), [Windows 서비스](windows-line-pc-first-run-2026-12-23.md), [검사 처리 시간과 안전성 수정](inspection-throughput-2026-12-19.md), [촬영 근거 제안](design-capture-evidence-2026-12-22.md)
- **서비스 운영** — [운영 준비 점검](service-readiness-audit-4.md), [백업 파일](backup-stores-report-2026-12-24.md), [설치부터 제거까지의 첫 시험](customer-life-2026-12-29.md), [업데이트와 복원의 답 차이](customer-life-2026-12-30.md), [업데이트 뒤 평가·사본 대조와 전 과정 재시험](update-keeps-knowledge-2026-12-29.md), [업데이트 안내 초안](update-notes-draft-2026-12-23.md)
- **도우미와 시험 환경** — [도우미 시험](assistant-qualification.md), [승인 카드 병합과 CSV 호환](merge-rc-astra-1-2026-12-29.md), [구독 연결 검토](assistant-chatgpt-login.md), [Linux 백엔드 전체 회귀 기준선](test-baseline.md), [출시 전 GPU 점검 절차](gpu-lane-2026-12-29.md), [간헐적 시험 실패와 오래된 검사 파일의 판정 복구](flaky-tests-2026-12-22.md)
- **도입 검토** — [구매자 관점](buyer-evaluation-2026-12-19.md), [시장과 문헌 조사](../research/README.md)
