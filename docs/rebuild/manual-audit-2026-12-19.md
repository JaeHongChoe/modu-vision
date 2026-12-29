# 사용 설명서 대조 · 2026-12-19

`docs/manual/`의 설명서 쪽을 제품 코드(`backend/`, `web/src/`, `integrations/`, `deploy/`)와 화면 문구(`web/src/messages*.ts`)에 대조했다. 개발 서버에서 웹을 띄우고 가짜 어댑터의 샘플 프로젝트와 예시 프로젝트로 오늘, 사진과 이름표, 운영 현황, 폴더 검사, 관리 요약 화면을 열었다. 제품 코드와 제품 문구는 고치지 않았다.

심각도는 과제에서 정한 기준이다. major는 설명서를 따르면 잘못되거나 안전하지 않은 행동을 하거나, 그 단계를 할 수 없는 경우다. minor는 말이나 이름이 다른 경우다.

## 1. 고친 불일치

| 심각도 | 쪽 | 설명서가 말하던 것 | 제품이 하는 일 |
| --- | --- | --- | --- |
| major | `docs/manual/administrator.md` 운영 모델 지정 | 운영 모델을 지정할 수 있는 사람이 저장 평가의 최솟값을 1장 이상으로 바꿀 수 있다. | 하한은 30장이다. 화면은 `최소 불량 사진 수는 30장보다 적게 정할 수 없습니다`(`web/src/messages.operation.ts` `belowFloor`)라고 하고, 30장 미만은 저장하지 않는다(`web/src/screens/operation/criterion.ts` `MINIMUM_FLOOR`, `backend/api/v2/designation.py` `MINIMUM_FLOOR`와 `save_pass_criterion`의 `minimum_below_floor`). 같은 쪽의 [저장 평가 기준 변경](../manual/auto-pass.md#저장-평가-기준-변경)은 이미 30장으로 적혀 있어, 관리자 안내만 따르면 30장보다 적게 정해도 되는 것으로 읽힌다. 30장 이상으로 고쳤다. |
| minor | `docs/manual/administrator.md` 검사 시작 | 폴더 검사에서 한 번에 올릴 수 있는 장수와 용량을 적지 않았다. | 화면은 `한 번에 최대 5,000장, 4 GiB까지`(`web/src/messages.ts` `uploadNote`)라고 하고, 서버도 같은 한도다(`backend/api/v2/inspection.py` `MAX_INSPECTION_BYTES`, `backend/api/v2/routes.py` `MAX_FILES`). 한도를 넘기면 나누라는 문장을 검사 시작 1번에 넣었다. |

불일치는 major 1건, minor 1건이다.

## 2. 맞는지 확인한 것

- 설명서 목차의 14쪽은 `web/src/messages.help.ts`의 `pages`와 같은 순서이고, 쪽 파일은 모두 있다. `verification-findings.md`는 제품 도움말에 넣지 않는 내부 기록이라 목차에 없다(`web/src/screens/help/manual.ts`가 같은 파일을 묶음에서 뺀다).
- 쪽 사이 링크와 절 링크, 그림은 화면 안의 설명서 시험이 확인한다. 설치 문서와 평가 문서로 가는 링크는 같은 시험이 오프라인 절 하나와 짝이 맞는지 확인한다.
- 목표 미검률 기본 5%, 상한 5%, 0.1 단위(`backend/api/v2/store.py` `DEFAULT_MISS_RATE_TARGET`, `web/src/screens/access/criteriaDraft.ts`). 놓친 불량 0건일 때 현장 확인에 필요한 수는 97개다(`backend/api/v2/sequential_gate.py` `needed`). 보고서 예의 41개와 상한 약 11.2%, 남은 56개도 같은 식으로 맞다.
- 저장 평가의 최소 불량 사진 수는 기본 30장이고 그 아래로 정할 수 없다. 자동 합격 예외와 `근거가 모자라도 먼저 허용…`은 어떤 유형에도 없고 서버가 요청을 거절한다(`backend/api/v2/exception_policy.py`). 설명서의 자동 합격 쪽은 이 기준과 같다.
- 로그인 차단은 기기 표시가 없는 브라우저 묶음 10회, 기기 표시가 있는 브라우저 5회, 차단 15분이다(`backend/engine/shared_accounts.py` `LOCK_AFTER`, `DEVICE_LOCK_AFTER`, `LOCK_SECONDS`). 주소별 1분 30회, 예비 3회, 서버 전체 480회는 `backend/team_server.py` `FailureWindow`와 같다. 로그인 유휴 8시간, 최대 12시간은 `MODU_SESSION_IDLE_HOURS`와 `MODU_SESSION_MAX_HOURS`의 기본값과 같다.
- 맡기는 30분 뒤 풀린다(`backend/api/v2/review_claims.py` `CLAIM_TTL`). 두 사람 확인 비율은 0~100 정수다(`backend/api/v2/review_queue.py`). 표본 확인 기한은 1~168시간, 기본 24시간이다(`backend/api/v2/field_settings.py`).
- 이름표 일치의 IoU 하한 0.1, 기본 일치 기준 50%, 설정 범위 30~95%, 최근 5,000건은 `backend/api/v2/label_quality.py`와 같다.
- 검출 입력은 하위 10백분위 8픽셀과 4픽셀 미만 4%로 고르고, 전체 사진은 416부터, GPU에서만 640과 타일을 본다(`backend/engine/dense_auto.py`). 촬영 안내의 표와 같다.
- 라인 점검 명령의 항목은 `config`, `key-file`, `certificate`, `line-key`, `clock`, `plc`, `spool`, `camera` 여덟 개다(`integrations/gateway/doctor.py`). Windows 절차가 실기 검증 전이라고 적은 문장은 점검표의 미검증 목록과 같다(`docs/rebuild/line-windows.md`).
- 가짜 어댑터에서 확인한 화면 문구는 설명서와 같다. 샘플은 `샘플로 시작` 뒤 양품 12장·불량 12장이고 `샘플 사진입니다.`가 나온다. 오늘 화면의 확인 단추는 `맡고 확인 시작`이다. 운영 묶음은 `현황` · `검사` · `모델` · `기록`이다. 폴더 검사의 한도는 화면에 `한 번에 최대 5,000장, 4 GiB까지`로 나온다. 관리 요약의 구역 이름은 `요약`, `서버 폴더`, `라인 연동`, `결정 기록`, `GPU`, `사전 학습 파일`, `저장 공간`, `도우미 설정`이다.

## 3. 제품이 설명서와 다르게 보이는 곳

아래는 2026-12-19 대조 당시 설명서를 고치지 않은 기록이다. 같은 날 제품 문구를 고친 뒤 설명서 인용을 새 문구에 맞추었다. 당시 화면이 어떻게 달랐는지는 아래 두 항에 그대로 둔다.

1. 검사 화면의 판정 기준 접힘이 담당자 예외를 현재 조건처럼 말한다. `web/src/messages.ts`의 `policyFrozen`은 `각 사진의 자동 합격 여부는 판정 시점의 운영 모델, 저장 평가, 담당자 예외와 현장 검증 설정에 따라 결정됩니다`라고 한다. `web/src/screens/inspection/RunView.tsx`가 이 문장을 검사 기록에 보인다. 서버는 어떤 유형에서도 예외를 받지 않고, 저장된 예외는 판정에 쓰지 않는다(`backend/api/v2/exception_policy.py`). 같은 파일의 `policyOverride`(`계정이 자동 합격 예외를 허용했습니다`)는 이전 기록의 `autoOkOverride`가 남아 있을 때 검사 기준 줄에 붙는다(`web/src/domain/inspection.ts`). 고친 뒤 `policyFrozen`은 판정 시점의 운영 모델, 저장 평가와 현장 검증 설정만 말한다. `policyOverride`는 이전 기록에만 남고, 그 검사를 접수할 때 예외를 허용했으며 더 이상 판정에 쓰지 않는다고 말한다.
2. 운영 현황의 재지정 확인과 현장 확인 누적이 `묶음`을 센다. `web/src/messages.operation.ts`의 `reentryCounts`는 `새로 확인한 독립 묶음`, `reentryHold`는 `불량 N묶음`과 `양품 1묶음`, `fieldMisses`는 `현장 확인 누적 · … N묶음`이다. `web/src/messages.ts` 용어집은 현장 근거의 단위를 `불량 부품 N개`로 두고 `N묶음`을 쓰지 말라고 적는다. 근거 보기의 다른 문장은 이미 `개`를 쓴다(`web/src/messages.evidence.ts`). 설명서는 화면에 나오는 이름(`새로 확인한 독립 묶음`, `현장 확인 누적`)을 그대로 인용하므로 그 인용은 남겨 두었다. 고친 뒤 그 수는 부품 수로 표시한다. 서버는 같은 사진·같은 부품으로 묶인 근거를 부품 하나당 1로 세므로 계산은 바꾸지 않았다. 설명서 인용도 새 문구에 맞추었다.

## 4. 실행

개발 서버에서 웹 패키지를 설치한 뒤 설명서 시험을 실행했다.

```text
cd web && npm ci --cache="$TMPDIR/npm-cache" --no-audit --no-fund
npx vitest run src/screens/help/manual.test.ts src/screens/help/manualIndex.test.ts src/manualPhrases.test.ts --reporter=verbose
```

결과: 시험 파일 3개, 시험 127개 통과, 실패 0개, 건너뜀 0개. 고친 뒤 같은 시험과 변경 파일의 prettier 확인을 다시 실행한다. 백엔드 전체 시험은 돌리지 않았다. 제품 코드를 바꾸지 않았고 설명서 시험이 인용과 링크를 확인하기 때문이다.

웹은 개발 서버의 이 작업 사본에서 개발 서버로 띄웠다. 보고를 마친 뒤 그 프로세스와 로컬 터널을 중지한다.
