# 첫 사용 점검 변경의 독립 검토 (2026-12-19)

## 판정

**불량 통과, 판정 유실·오적용, 권한·로그인 차단 우회에 해당하는 결함(major)은 찾지 못했습니다. minor 결함 1건(RF-1)이 있습니다.** RF-1은 운영 모델 지정 창의 사유 요구가 특정 기록 상태에서 빠지는 문제입니다. 자동 합격을 여는 판정 근거(`stored_pass_facts`, `pass_criterion`)는 더 엄격해졌으며 결함을 통과시키지 않습니다.

- 검토 범위: `git diff e22123650...50d2989df`. `rebuild/web-simple`의 병합 `ed1050b21`로 들어온 `JaeHongChoe/polish-astra-1`의 32개 커밋입니다. 병합 커밋 `50d2989df`에서 손으로 해소한 부분(`git show --cc`)도 따로 읽었습니다. `e22123650`이 병합 기준이므로 범위에는 보안 병합 `d349c9945`에서 새로 들어온 변경도 포함됩니다.
- 현재 HEAD(`7bb6d1c9f`)에서 아래 지적과 인용한 줄이 그대로 있는지 다시 확인했습니다.
- 등급: major는 결함이 통과할 수 있거나, 판정이 사라지거나 다른 사진에 적용되거나, 권한·로그인 차단을 우회할 수 있는 경우입니다. 나머지는 minor입니다.
- 제품 코드는 고치지 않았습니다. 결함마다 엄격한 xfail 시험을 `backend/tests/test_review_firstuser_2026_12_19.py`에 두었습니다.

## 결함

### RF-1 (minor) 시험 사진 점수를 다시 계산할 수 없으면 지정 창에서 시험 사진의 놓친 불량이 사라짐

**위치**

- `backend/api/v2/training_options.py:1563-1565` `recorded_test_facts`: 분류 점수 기록(`classification_assessment.read`)이 있으면 `assessment.facts("test")`만 돌려줍니다. 시험 사진 행을 다시 계산하지 못해 `None`이 나와도 저장된 평가(`_saved_results` → `designation.test_facts`)로 넘어가지 않습니다.
- `backend/api/v2/designation.py:606-615` `classification_training`: 같은 경우 `record["evaluation"]`을 `None`으로 덮어씁니다. 이 값은 학습 당시 양품 이름표로 놓친 불량을 지키는 장치입니다. 양품 이름표를 바꾸어도 놓친 불량이 지워지지 않게 합니다.
- `backend/api/v2/classification_assessment.py:14-47` `test_rows`: 사진 번호가 없는 행이 하나라도 있으면 `None`을 돌려줍니다. 확신도가 없거나, 사진 번호가 겹치거나, 혼동 행렬·고정 결과와 다르거나, 시험 사진을 후보 선택에 쓴 경우에도 같습니다. 결과 경로는 학습 당시 파일과 사진을 대응하지 못하면 사진 번호를 비워 둡니다(`backend/api/v2/routes.py:2544`, `photoId=at_training.get(key)`).
- 사유 요구는 `backend/api/v2/designation.py:658-662`에서 `candidateTest`의 `missed`·`misclassifiedDefects`, `candidateTraining`의 `validationMissed`·`validationMisclassifiedDefects`, `has_misses(evaluation)` 중 하나로 정합니다.

**재현 조건과 결과**

검증 사진은 불량 4장을 모두 맞혔고 시험 사진에서 불량 1장을 양품으로 분류한 분류 모델입니다. 시험 행 하나의 사진 번호가 비어 있습니다.

- 범위 이전 경로(점수 기록 없음): `recorded_test_facts`와 `classification_training().evaluation` 모두 `missed=1`입니다. 지정 창은 사유를 요구합니다.
- 범위 이후 경로(점수 기록 있음): `recorded_test_facts`는 `None`을 돌려줍니다. `classification_training`은 `evaluation=None`, `validationMissed=0`, `validationMisclassifiedDefects=0`을 돌려줍니다. 검증 사진 집계만 남아 위 조건이 모두 거짓이 되므로 사유 없이 지정할 수 있습니다. 같은 이유로 모델 목록의 시험 열도 놓친 불량 1장 대신 미측정으로 바뀝니다(`training_options.py:1415` 이후).

**영향**

자동 합격은 열리지 않습니다. `stored_pass_facts`(`designation.py:905-913`)는 점수와 저장 평가가 어긋나면 `None`을 돌려줍니다. 그러면 `pass_criterion`이 `stored_evaluation` 규칙을 만들지 않습니다. 결함이 통과하지는 않으므로 minor로 분류합니다. 다만 FU-01의 원칙 "근거가 없다는 것을 0장으로 측정했다고 표시하지 않는다"(`designation.py:611-612` 주석)와 어긋나고, 범위 이전보다 지정 게이트가 약해졌습니다.

**시험**

- `test_preconditions_the_stored_evaluation_records_one_missed_defect`(통과): 재현 조건을 확인합니다. `test_rows`가 실제로 `None`인지, 저장 평가로는 1장이 놓친 불량인지, 점수 기록이 없으면 두 입력 모두 놓친 불량을 유지하는지 봅니다.
- `test_held_out_miss_is_kept_when_its_scores_cannot_be_replayed`(strict xfail): `recorded_test_facts`의 결과에 놓친 불량이 있어야 합니다.
- `test_training_role_guard_keeps_the_held_out_miss`(strict xfail): `classification_training`의 세 값 가운데 하나는 놓친 불량을 알려야 합니다.
- `classification_assessment.read`만 같은 형식(`Assessment`, 실제 `test_rows`, 실제 `validation_counts`)의 대체 함수로 바꿨습니다. 학습한 신경망 없이 재현하기 위해서입니다. 그 뒤는 모두 제품 코드입니다. `--runxfail`로 실행하면 두 시험 모두 의도한 단언에서 실패합니다(`evaluation=None`, `validationMissed=0`).

**조치(2026-12-19, `JaeHongChoe/fx-rf1`)**

시험 사진 점수를 다시 계산하지 못하면 저장된 평가를 그대로 씁니다. 결과 화면, 모델 목록, 지정 창의 시험 결과와 학습 당시 평가가 모두 같습니다. 모델 목록에는 저장된 숫자와 함께 다시 계산하지 못했다는 표시가 붙습니다. 지정 창은 어느 쪽이든 놓친 불량이 있으면 사유를 요구합니다. 다시 계산하지 못한 시험 결과만 있어도 사유를 요구하며, 대조하지 못한 사진 수를 한 문장으로 알립니다. 사진 번호 누락, 확신도 누락, 사진 번호 중복, 혼동 행렬 또는 고정 결과와의 불일치, 후보 선택에 쓴 시험 사진에 같은 규칙을 적용합니다. 자동 합격 규칙은 바꾸지 않았습니다. 위의 두 xfail 표시는 시험 본문을 바꾸지 않고 지웠습니다. 사유별 시험은 `backend/tests/test_held_out_replay_fallback.py`에 있습니다.

## 결함이 아니라고 판단한 항목과 근거

### 1. 재검 확정의 부하(묶음 저장, 같은 사진 연속 확정, 두 사람 동시 확정, 상태 변경 뒤 도착, 시간 초과 뒤 재시도)

- **모든 쓰기의 리비전 대조**: `change_decision`(`backend/api/v2/inspection.py:2054` 이후)은 묶음 안에서도 사진마다 `policy_revision`과 `decision_revision`을 같은 트랜잭션에서 다시 읽고 대조합니다(`:2070`). 앞선 확정이 같은 트랜잭션에서 리비전을 올리면 뒤의 같은 리비전 요청은 409 `revision_conflict`로 거절됩니다. 같은 사진이 두 번 적용되지 않습니다.
- **묶음 처리**(`_commit_review`, `:2003`): 같은 실행 폴더와 같은 확인자의 요청만 프로젝트 잠금 하나에서 차례로 처리합니다. 업무 규칙 거절은 그 사진의 savepoint만 되돌립니다. 그 밖의 예외와 커밋 실패는 묶음의 모든 요청에 같은 예외를 돌려줍니다. 저장되지 않은 요청이 성공 응답을 받는 경로는 없었습니다. 범위의 변경(`ccbcad41a`)은 `inspection_counts.ensure`를 잠금 안으로 옮긴 것뿐입니다. 판정 규칙은 그대로입니다.
- **철회된 합격의 재저장**(병합 해소분, `backend/api/v2/carried.py:183`): 같은 묶음에서 앞선 확정이 사본을 `carry_pending`에 올리면 그 사본에 대한 오래된 확정은 409로 되돌립니다. 이전에는 사람이 확정하면 대기 행을 지웠습니다(`delete from mes.carry_pending`). 이제는 지우지 않고 거절하므로 과거 근거로 합격이 다시 저장되지 않습니다. 대기 행이 남아 있는 동안 그 사진은 확정할 수 없습니다. 이것은 과잉 거절 방향입니다.
- **두 사람 동시 확정**: 확인자가 다르면 묶음은 따로 만들어지지만 같은 프로젝트 잠금을 차례로 얻습니다. 뒤의 요청은 앞의 커밋 결과로 리비전을 대조합니다.
- **브라우저 전송 제한**(`web/src/api/http/index.ts:173`, `:199`, `:1735`): 확정은 동시에 4개까지만 보내고 나머지는 누른 순서대로 기다립니다. 본문, 사진 번호와 리비전은 누를 때 고정됩니다(`useDecisions.ts`의 `record`). 그 사이 사진이 바뀌면 서버가 409로 거절합니다. 화면은 서버 응답을 받은 뒤에만 저장된 행(`saved`)과 '방금 확정'을 표시합니다. 자동 재시도는 없습니다. 응답이 유실되어 다시 누르면 앞선 저장 때문에 409가 나고, 목록을 다시 읽으면 저장된 판정이 보입니다.
- **관찰(결함 아님)**: 전송을 기다리는 확정은 페이지를 닫거나 새로 고치면 보내지 않습니다. 그동안 화면은 '기록하는 중…'을 표시하고 저장되었다고 표시하지 않습니다. 해당 사진은 서버에서 재검 대기로 남으므로 불량이 통과하지 않습니다. 남은 재검 수는 응답 전에도 줄어듭니다. 완료 안내는 `inFlight === 0`일 때만 나옵니다.

### 2. 오늘의 집계 요청과 재요청

- **권한**: `_today`(`backend/api/v2/review_queue.py:395`)는 볼 수 있는 프로젝트(`visible_projects`)를 차례로 읽습니다. 프로젝트마다 역할을 다시 읽어 `review` 동작이 없으면 결과에서 뺍니다(`:429`). 다른 사람이 맡은 항목은 포함하지 않습니다. 첫 프로젝트 외의 조건(`includeClaimed`, `kind`, `offset` 등)을 함께 보내면 422로 거절합니다. 응답에는 프로젝트 이름이 없고 번호만 있습니다. 이름은 이미 권한을 확인한 프로젝트 목록에서 가져옵니다. 라인 키는 판정 경로(`/infer`) 외에는 인증되지 않습니다(`backend/team_server.py`).
- **수량**: 다른 프로젝트도 같은 `_read_queue(summary=True)`로 계산하고 잘라 내지 않습니다(`today=True`). 시험 `test_today_groups_returned_copies_and_opens_the_first_reviewable_photo`가 다른 프로젝트에서 읽은 묶음과 해당 프로젝트에서 직접 센 묶음이 같고 `kind=blocked` 목록의 수와도 같음을 확인합니다. 읽지 못한 프로젝트는 0건이 아니라 `unavailable`이나 누락으로 표시합니다(`useQueueRows`, `TodayQueue.tsx:148`).
- **오래된 응답**: 오늘의 확인 목록은 새 조회가 끝나기 전에는 이전 목록과 시작 단추를 보이지 않습니다(`pending`). 홈 요약(`invalidateEvidenceSoon`, `web/src/api/hooks.ts:991`)은 확정 전에 시작한 조회를 중지하고, 확정 뒤에 시작한 조회만 결과로 씁니다. 표시가 늦어질 수는 있지만 서버의 판정 게이트에는 영향이 없습니다.

### 3. 관리자 복구와 로그인 차단 해제

- `reset-admin-password`(`backend/team_server.py:733`)는 서버 터미널(`isatty`, `:667`)에서만 동작합니다. 서버가 쓰는 설치 잠금(`data_lock`, `flock` 배타 잠금)을 얻어야 하므로 서버가 실행 중이면 거절됩니다. 데이터 폴더의 계정 저장소에 쓸 수 있는 사람만 실행할 수 있습니다. 그런 사람은 이미 서버의 관리자 권한을 가진 것과 같습니다.
- 사용 중인 비밀번호 로그인 관리자만 대상입니다. 사내 계정 전용 관리자, 비활성 계정, 일반 계정은 거절합니다. 임시 비밀번호(`must_change_password=1`), 세션 종료, 이 계정의 로그인 실패 기록 삭제, 감사 기록(`account.password.local`, `operator_uid`)을 한 트랜잭션에 씁니다. 서비스 로그는 커밋 뒤에만 남깁니다.
- 웹에서 차단을 푸는 경로는 이전과 같습니다. 관리자의 비밀번호 재설정과 재활성화만 차단을 풀 수 있습니다. 범위의 변경은 로그 기록 시점을 커밋 뒤로 옮긴 것뿐입니다. 다른 계정이나 주소 단위 차단은 지우지 않습니다.

### 4. 약해진 시험

- `skip`, `xfail`, `fixme`의 추가와 대기 시간 연장을 범위 전체에서 찾았지만 없었습니다. `untilWhileMoving`(`web/e2e-http/site-helpers.ts`)은 이 범위에서 바뀌지 않았습니다.
- 지워진 단언은 대부분 용어 변경입니다. '정상 이름표'는 '양품 이름표'로, '시험 검사'는 '비운영 검사'로, '자동 합격 허용'은 '자동 합격 예외 허용'으로 바뀌었습니다. 확인 문구 시험은 이전 문구도 거절되는지 추가로 확인합니다(`test_exception_release_and_retention_require_different_confirmations`).
- `web/e2e-team/second-check.spec.ts`의 기대값이 바뀐 것은 기준 브랜치의 동작 변경 때문입니다. 다른 의견이 나오면 표본이 아니어도 첫 판정을 취소합니다. 이 변경은 더 엄격한 방향이며 해당 사진을 직접 지정해 확인합니다.
- `test_quality_real_data.py`와 `test_operating_model.py`의 단언 변경은 새 필드(`testCounts`, `misclassifiedDefects`)를 더하는 것입니다. 기존 비교는 남아 있습니다.

### 5. FU-01~FU-18의 기본값·게이트·권한 변경

- FU-01: 분류의 '놓친 불량'이 판정 기준을 적용한 합격 후보 수로 바뀌었습니다. 승인 게이트는 `misclassifiedDefects`(양품으로 오분류한 불량)도 막도록 넓어졌습니다(`has_misses`, `designation.py:373`; `pass_criterion`, `:982`). 후보 선택 순위는 이전처럼 오분류를 셉니다. 예외는 RF-1입니다.
- FU-03: 같은 내용의 사진은 판정 없이 '건너뜀'으로 기록합니다(`watch.py:58`, `decision_records.py:136`). 판정 웹훅으로 보내지 않고 합격 사본도 만들지 않습니다. 이전에는 같은 이름의 파일이 다른 내용으로 바뀌었다가 예전 사진과 같아지면 새 사진으로 받았습니다. 이제는 건너뜁니다. 그 부품은 판정을 받지 못할 뿐 합격으로 처리되지 않습니다. 같은 사진이 3장 이어지면 알립니다.
- FU-04: `init`은 기존 계정이 있으면 첫 관리자를 다시 만들지 않습니다. 대화형 입력은 두 번 일치해야 합니다.
- FU-11: 웹은 사진을 `order=name`으로 요청합니다. API 기본값(`added`)은 그대로입니다.
- FU-15: 확인 문구가 바뀌었고 이전 문구는 거절합니다. 사유와 권한 확인은 그대로입니다.
- 권한 표: `operation_day`만 `read`로 추가되었습니다(`access.py`). 프로젝트 확인(`routes._project`)을 거칩니다.

## 실행한 시험 (개발 서버, CPU)

- 새 시험 `backend/tests/test_review_firstuser_2026_12_19.py`: 통과 1, xfail 2(strict). `--runxfail`로 실행하면 두 xfail 시험이 의도한 단언에서 실패합니다.
- 범위가 바꾼 웹 단위 시험 41개 파일(`npx vitest run`): 41개 파일, 894건 통과, 실패 0건.
- 범위가 바꾼 백엔드 시험 30개 파일과 새 시험: 아래 '실행 결과'에 적었습니다.
- 브라우저 시험(e2e, e2e-http, e2e-team, e2e-assistant)은 실행하지 않았습니다. 실제 서버와 브라우저가 필요하고 서버 부하가 높았기 때문입니다.

## 실행 결과

범위가 바꾼 백엔드 시험 30개 파일과 새 시험 파일을 두 묶음으로 나누어 동시에 실행했습니다. `-p no:randomly`를 사용했습니다.

- 묶음 1(16개 파일, 새 시험 포함): 484건 통과, 2건 건너뜀, 2건 xfail(RF-1), 실패 0건, 18분 32초.
- 묶음 2(15개 파일): 1,549건 통과, 실패 0건, 26분 4초.
- 합계: 2,033건 통과, 2건 건너뜀, 2건 xfail, 실패·오류·XPASS 0건.
