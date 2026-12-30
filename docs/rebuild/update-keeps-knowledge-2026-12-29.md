# 업데이트 뒤에도 남는 평가와 복귀 전에 확인할 기록

공개 버전에서 시험 불량 2장을 놓친 모델이 업데이트 직후에는 ‘미측정’으로 보였습니다. 새 서버가 예전 그림 링크를 읽지 못해 평가 전체를 손상으로 처리했습니다. 기다려도 숫자가 돌아오지 않았습니다. 링크를 읽게 한 뒤에도 새 기준으로 재검에 보낼 2장을 빼서 0장으로 보였습니다.

이제 당시 평가에서 양품으로 분류한 불량 2장을 그대로 표시합니다. 파일이나 사진 방향을 확인하는 동안에는 ‘이전 평가’와 확인 중이라는 안내를 함께 표시합니다. 업데이트 때 처음 대조한 모델 파일이 평가 때와 같았는지는 증명할 수 없으므로 자동 합격을 보류합니다. 운영 모델 목록과 지정 전 확인, 결과, 예상 처리량에서 놓친 수를 대조했습니다.

## 업데이트 안내

- 예전 검사에서 모델이 참고한 위치를 다시 볼 수 있습니다. 저장된 그림 정보와 원본 사진이 맞을 때만 보여 줍니다. 기존 판정 CSV 열과 값은 그 자리에 두고 새 열을 뒤에 붙였습니다.
- **라인을 다시 열기 전에** 운영 현황에서 기록에 없는 합격 사본을 확인하십시오. 이전 버전이 복사 위치를 기록하지 않았다면 불합격으로 고쳐도 파일이 합격 폴더에 남습니다. 이름을 바꾼 폴더까지 직접 확인하고 해당 사본을 재검으로 옮기십시오. 복귀하면 새 불합격을 다시 반영하십시오.

- 첫 학습 전에는 학습·검증·시험에 쓸 사진의 예정 구분이 달라질 수 있습니다. 이미 학습한 사진은 기록된 구분을 유지합니다.
- 복귀 전에 추가한 사진, 바꾼 이름표와 부품 키, 학습한 모델, 저장한 평가표·보고서·비교, 동료에게 보낸 확인 요청을 대조하십시오. 평가표는 번호와 시각을, 긴 목록은 전체 건수와 첫 다섯 건을 표시합니다.
- 직접 만든 인증서에 로컬 이름 두 개만 있으면 그대로 둡니다. 사전 확인도 같은 기준을 씁니다. 오프라인 교체와 복귀 순서는 [현장 운영자 안내](offline-delivery.md)에 있습니다. 라이선스 검토가 끝나지 않아 묶음은 발행하지 않았습니다.

## 설치 전후에 값이 달라진 항목

| 항목 | 공개 버전 → 업데이트 뒤 | 판단 |
|---|---|---|
| models.test.missed, candidate·candidateTest·candidateTraining.evaluation, evaluationFacts, stored | 2 → 미측정 또는 0 → 2 | 오류 수정 |
| models.val, candidateTraining.validationMissed | 수치 없음 → 검증 점수를 현재 기준으로 계산 | 의도 |
| passCriterion.facts·reason, validationPolicy.reason, operatingEvidence | 과거 평가로 판단 → 파일 근거가 없어 자동 합격 보류 사유 안내 | 의도 |
| approvalRevision·releaseRevision·passCriterionRevision, exceptionEnabled, regionEvaluation·Hold·Revision | 기존 승인과 영역 정보 → 승인 갱신, 예외 해제, 영역은 별도 안내 | 의도 |
| routing-forecast.stored.missed, defectPhotosToAdd·fastest·holdReason | 종류 분류의 근거 없는 0 → 미측정, 보류에 따라 추가 불량 수와 방법 변경 | 의도 |
| routing-forecast.evaluation.personShareLow, daily.toPersonLow (불합격이 있으면 rejectSample·toPerson·personShare와 상한도) | 합격선이 없는 보류 모델의 불합격 후보 표본 0% → 표본 확인 비율(기본 5%). 사진 수와 판정은 같음 | 의도 |
| 결정 기록·검사 결과 CSV | 열 이름과 위치 변경 → 기존 열과 값 유지, 시간대·보류 등 추가 열은 맨 뒤 | 오류 수정 |
| heatmapUrl·heatmapLabel, explanationPhotos | 직접 그림 링크 → 열람 가능 여부와 그림 링크. 기존 검사에 저장한 위치를 원본과 대조해 표시 | 누락 수정 |
| 모델 package | 모델 파일 동일, 설명서와 예측 예제 변경 | 의도 |
| preview·image·view, label-exports | 미리보기 JPEG 색 처리, 내보낸 기록의 출처 추가. 원본과 표시 영역·이름표 유지 | 의도 |
| acceleration.applied·lastFallback·usage·checkedAt | 이전 실행의 승인·횟수 → 이전 승인과 현재 세션 재사용 구분, 시작 때 다시 점검 | 의도 |
| decision-webhook.attempts, enabled·configuredBy·url·pendingCount | 만료 예고 1건 추가, 복원 때 수신 주소·인증 정보 제외 | 의도 |
| server/pretrained.items·installDir, inspection-folders.orderRevision | 설치 가능 항목 추가, 복원 경로 변경, 폴더 권한도 순서 확인에 반영 | 의도 |
| training/catalogue.epochs·typicalUse, estimate.basis·estimatedSeconds·trainingDevice | 새 학습의 권장 설정과 시간 추정 변경 | 의도 |
| session·clock·operation-day, line-response·selection, copy-reports·retention | 접속과 조회 시각, 집계 구간과 확인 시각 갱신 | 의도 |
| admin-summary.alerts, backup·backups, disk-usage·freeBytes | 보류·인증서 알림, 백업·복원 이력과 일정, 사용량·여유 공간 갱신 | 의도 |
| inputChanges.count·edited | 중복 확인 뒤 양불 32장·종류 36장을 수정으로 표시 → 원본이 같고 픽셀 해시만 처음 추가했다면 0장 | 오류 수정 |
| photos.split | 학습 전 이상 탐지 사진 4장의 예정 구분 중 최초 조사에서 2장, 재실행에서 4장·2장 이동 | 의도 |

## 확인 결과와 남은 일

- mvg 52450597500, 설치 시험 5건 모두 통과. 각 전용 CPU 머신에서 합성 사진만 썼습니다. Ubuntu 22.04와 24.04에서 각각 GET 1,383건을 대조했습니다. 최초 1,605건에서 과제에 맞지 않는 요청을 빼고 결정 검색과 저장본을 더한 목록입니다. 두 곳 모두 놓친 불량 2장, 예전 검사 그림 12장, 양불 판정 6건과 사본을 확인했습니다. 합격 사본 1장을 안내에 따라 재검으로 옮기자 복귀·복원 2회·재설치 뒤에도 합격 사본은 0장이었습니다. 중단 시험은 각각 7가지, 오프라인 교체와 복귀 때는 기존 판정 8건을 확인했습니다.
- 분류는 실제 학습했습니다. 검출·분할·이상 탐지는 합성한 엔진 결과로 공개판 저장 코드를 실행했습니다. 네 과제 모두 공개판에서 정한 학습 구분을 저장하고 목록과 사진 페이지를 대조했습니다.
- 개발 서버 공유 부하에서 mvr로 복귀 비교만 별도 측정했습니다. 같은 자료를 양쪽에서 읽었습니다. 마스크가 장당 20,480바이트인 사진 10만 장, 프로세스 1개, 1분 부하 32.33→32.54에서 8.35초, 최대 상주 메모리 100,260 KiB, 차이 0건입니다.
- mvg 52446703780에서 검사 CSV와 그림 3건, mvr에서 방향·평가 표시 11건과 실제 검사 그림 1건 통과. 1366×768과 1920×1080에서 운영 모델 목록의 확인 중 안내와 이전 평가 2장, 재검 사진의 표시 전후를 확인했습니다. 작은 화면의 상세 설명은 스크롤해야 보입니다. mvr 웹 단위 시험 3,144건, 형식 검사와 린트, 생성기 3개 대조가 통과했습니다.
- mvr 백엔드 46개 파일에 공개 실행에서 뺀 13개를 포함했습니다. 1,243건 통과, 32건 예상 실패, 5건 실패, 건너뜀 0건입니다. 검출·분할의 열 위치 두 건과 양품 변경 뒤 이전 수치 두 건의 기대값을 고쳐 UTF-8 검사 등과 다시 실행했습니다. 87건 통과, 1건 실패입니다. 백엔드 전체 시험은 통합 때 실행합니다.
- 남은 실패는 `backend/tests/test_one_verdict_at_every_exit.py::test_only_a_standing_automatic_pass_can_leave_its_photo_out_of_a_backup`입니다. 개발 서버의 여유 공간이 19.7%여서 자동 합격 사진을 저장하지 않았습니다(공유 부하 20.31, 저장 기준 20% 초과). 기존 시험의 여유 공간 조건을 적용한 mvr 재실행은 1건 통과했습니다. 제품 기준은 유지했습니다. 시험·측정과 임시 서버가 끝난 것을 확인하고 개발 서버 작업 폴더를 지웠습니다.
