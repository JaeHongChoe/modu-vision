# 첫 여정 다듬기 독립 검토 · 2026-12-19

검토 범위는 `JaeHongChoe/polish-astra-1`의 `ed1050b21..1a988e892`(51커밋, 병합 전)입니다. 근거는 `git diff ed1050b21..1a988e892`와 개발 서버의 시험 실행이며, 작업 기록(`polish-ledger-2026-12-13.md`)은 작성자의 설명으로만 참고했습니다. 제품 코드는 고치지 않았습니다. 결함은 이 브랜치의 `backend/tests/test_review_astra_walk_2026_12_19.py`에 엄격한 예상 실패(strict xfail) 시험으로 남겼습니다.

## 판정 요약

| 묶음 | 커밋 | 판정 |
| --- | --- | --- |
| 로그인·사용자 관리·사전 학습 파일 안내 | `a4a3c50fa` `bd1e963fc` `1a63f851a` | 병합 가능 |
| 시험 대기와 재전송 시험 | `3ce25e3ed` `fad4717a8` `294f91fd1` | 병합 가능 (`fad4717a8`의 대기 연장은 아래 3절에 기록) |
| 운영·재검·라인 안내와 합격 사본 | `e339c74e9` `09e5189f5` `262a9d70d` `cfb4b8c42` `72e5cdf85` `ba25a934d` `0663d4e8b` `9ed054c88` `b0760a438` `566b6cb5a` | 병합 가능. 단, 이 범위가 고치지 않은 라인 두 사람 확인 결함(AW-1)은 소유자 결정이 필요합니다 |
| 분류 오분류 수치·모델 비교·점수 자릿수 | `8fb6228e6` `b95e46cc5` `8c4bc84f4` `14da9fafd` `e1f37c490` `ef814d201` | 병합 가능 |
| 도우미 승인 카드·첨부·등록 폴더 가져오기 | `16ed15f75` `2f4ed9cfe` `98d391015` `643158bde` `7c6b56085` `1ef3bacad` `e8878d9bf` `85baeeda6` `546d9de28` `017739f07` `dcde995cd` `ca2ddf042` `3da1804f9` `b251dd28c` `cb359004a` `3c8badbb6` `2576b1afe` `5bef51e31` | 먼저 수정: `cb359004a`(AW-4, 이 범위의 시험 3건 실패)와 `7c6b56085`(AW-2, AW-3). 모두 경미. 나머지는 병합 가능 |
| 데이터·이름표 초안·편집기·문자 읽기·도우미 배치 | `99c9b60cb` `51093dd96` `b91065ec8` `4d79379bb` `0d02f6025` `535332552` `d5b0eea63` `0bc0006da` `00b86d485` `750af8f03` | 병합 가능 (용어 AW-5는 소유자 결정) |
| 작업 기록 | `1a988e892` | 병합 가능 |

결론: 이 범위에서 불량이 합격으로 나가는 쪽으로 바뀐 판정 규칙, 자동 합격 조건, 두 사람 확인 조건, 권한 검사, 중지 조건, 기준값·기본값은 찾지 못했습니다. 작성자가 "판정과 자동 합격 조건은 바꾸지 않았다"고 한 주장은 서버 코드에서 확인됐습니다. 주요 결함 1건(AW-1)은 이 범위 이전부터 있던 것이며 작업 기록에도 미종결 차단 항목으로 남아 있습니다. 이 범위가 만든 결함은 경미 3건(AW-2, AW-3, AW-4)이며, 그중 AW-4 때문에 이 범위에서 바꾼 시험 파일 `test_assistant_transcript_preview.py`의 3건이 HEAD에서 실패합니다.

## 1. 판정·권한·중지 조건 (가장 먼저 본 항목)

서버에서 바뀐 파일은 `backend/api/v2`의 13개와 `backend/assistant`의 17개입니다. 판정에 쓰는 `verdict.py`, `designation.py`, `classification_assessment.py`, `field_evidence.py`, `decision_records.py`, `line_inference.py`는 이 범위에서 바뀌지 않았습니다.

- `routes.py`: 이름표 만들기와 이름 바꾸기에 `_check_approval_revision`을 더했습니다(`routes.py:1545`, `routes.py:1570`). 헤더가 없으면 아무 일도 하지 않으므로 화면의 직접 호출은 그대로이고, 도우미 승인 뒤 프로젝트가 바뀌었으면 거절합니다. 더 엄격해졌습니다. `defectPixels`는 사진 보기에서 `segmentation.view`로 옮겼을 뿐 값은 같습니다.
- `training_options.py`: 비교 결과와 모델 목록에 `misclassifiedDefects`, `defects`, 사진별 `misclassifiedDefect`를 덧붙입니다(`training_options.py:823-856`, `training_options.py:1489-1490`). 저장된 점수만 읽고 다시 평가하지 않으며, 서버의 `missed`와 맞지 않으면 덧붙이지 않고 원래 기록을 돌려줍니다. 순위 허용(`rankingAllowed`)과 `missed` 계산은 그대로입니다.
- `inspection_folders.py`·`label_exchange.py`: 등록 폴더 이름표 가져오기가 `label_input()` 하나를 거칩니다(`inspection_folders.py:205-229`). 역할 검사(`import_labels_folder`), 이름 중복 거절, 프로젝트 저장 경로와 겹치는 폴더 거절, 등록 당시 폴더의 장치·inode 대조가 더해졌고, 미리 보기 토큰에 폴더 수정 번호가 들어갑니다(`label_exchange.py:768`). 모두 더 엄격해졌습니다.
- 화면: `ReviewMode.tsx`의 합격 두 번 누르기 조건(`confirmPass`, `ReviewMode.tsx:424-431`)은 그대로이고, 바뀐 것은 대기 중 안내 문장(`passConfirmation`)뿐입니다. 라인 재검의 두 번 누르기와 `LineReview.tsx:293`의 독립 확인 문구도 그대로입니다.
- 도우미: 승인이 필요한 쓰기 목록은 `route_policy.classify()`가 계속 강제합니다. 승인 카드에 값 목록(`writeValues`)이 없거나 불완전하면 화면이 승인 단추 대신 경고를 보입니다(`web/src/assistant/http.ts:96-97`, `approvalPreview.ts:131-132`). 첫 단계에서 최근 모델의 결과를 자동으로 여는 호출을 없앴습니다(`runtime.py:1745` 부근). 결과를 열면 자동 후보의 첫 시험 평가가 실행될 수 있으므로 읽기 전용 질문에서 더 안전합니다.

### AW-1 · 주요 · 이 범위 이전부터 · 라인 재검 합격이 두 번째 사람의 동의 전에 라인에 합격으로 답해짐

- 근거: `backend/api/v2/line_inference.py:614-645`의 `confirm_line`은 한 사람의 합격을 곧바로 `verdict="합격"`으로 저장합니다. 두 사람 확인 대상인지 판단하는 `decision_records.current_check()`(`decision_records.py:615-618`)는 `source == "api"`인 라인 기록에 대해 `None`을 돌려줘 확인 대상에서 뺍니다. 그래서 두 사람 확인 비율이 100%여도 같은 요청 키로 다시 보내면 서버가 합격으로 답합니다.
- 재현: `test_review_astra_walk_2026_12_19.py::test_a_line_pass_is_not_answered_before_a_second_person_agrees`. 모델이 재검으로 보낸 라인 사진을 관리자 한 사람이 합격으로 확정한 뒤 재전송하면 `verdict: "합격"`, `reasons: ["operator_decision"]`이 돌아옵니다.
- 작업 기록의 첫 여정 14(차단)와 같은 결함입니다. 작성자는 판정 담당 작업을 기다린다고 적었고 이 범위에서는 고치지 않았습니다. 라인 사진을 두 사람 확인에 넣을지, 넣는다면 재전송에 무엇으로 답할지는 소유자가 정해야 합니다. 판정 규칙을 바꾸는 일이라 이 검토에서는 고치지 않았습니다.
- 같은 판정 담당 작업에 걸린 첫 여정 11(라인 응답의 부품 번호)과 22(검토 대기열·판정 저장·도우미의 처리 가능 판단 통일)도 미종결입니다. 22는 거절로만 나타나 불량 통과로 이어지지 않습니다.

## 2. 도우미

### 승인 카드의 값

`approval_values.py`의 `_rows()`는 실제 요청과 스키마를 함께 따라가며 이름이 없는 필드, 선언되지 않은 필드, 형이 맞지 않는 값이 있으면 카드 자체를 만들지 않습니다(422). 숨기는 값은 `_PRECONDITIONS`에 경로로 적은 동시성 확인값과 업로드 핸들뿐이며, 하나씩 대조해 저장값이 아님을 확인했습니다. 실행 직전에는 마지막 변환까지 끝난 요청(`{**path_args, **args, body}`)과 카드 목록의 해시를 다시 대조합니다(`runtime.py:984-996`). 설정 도구는 카드에 `nextSettings`를, 전송에는 `requestedSettings`를 쓰지만 수정 번호 확인 아래에서 두 값이 같은 저장 결과가 됨을 확인했습니다. 공급자의 예기치 않은 값이 카드 없이 저장되는 경로는 찾지 못했습니다.

새 프로젝트와 기존 프로젝트의 역할·방향 표시는 사용자 자신의 요청과 답변 문장(`r["message"]`, `user_answers`)에 해당 값이 명시된 경우에만 남깁니다(`project_creation.py`). 공급자의 질문이나 부정·조건 문장은 요청으로 세지 않으며, 해당하지 않으면 기본값(보기 전용, 방향 표시 끔)으로 돌아가거나 거절합니다. 과잉 거절 쪽입니다.

### AW-2 · 경미 · `7c6b56085` · 부분 변경에서 보내지 않는 값을 기본값으로 바꾼다고 표시

- 근거: `backend/assistant/approval_values.py:111-114`는 요청 본문(`body`) 바로 아래가 아닌 중첩 객체에서 생략된 필드를 스키마 기본값으로 채워 카드에 보입니다. `patch_project`의 `fieldSettings`는 `exclude_unset`으로 적용돼(`field_settings.py:35`) 생략한 `fieldPendingHours`는 저장값이 유지되는데, 카드에는 "현장 설정 · 표본 확인 기한 · 24시간 (기본값과 같음)"이 나옵니다. 저장값이 48시간이면 실제로 바뀌지 않는 값을 바꾼다고 보이는 셈입니다.
- 불량 통과나 값 숨김은 아니지만 승인 카드의 수치가 실제 저장과 다릅니다. 해시 대조는 같은 목록끼리 비교하므로 이 차이를 잡지 못합니다.
- 시험: `test_review_astra_walk_2026_12_19.py::test_the_card_does_not_show_a_default_for_a_value_the_partial_update_keeps[project-field-settings]`.

### 첨부 승인

파일 이름은 승인 대기 중인 사건과 같은 쪽의 응답(`pendingFiles`)으로만 보이고 저장되는 사건과 공급자 기록에는 들어가지 않습니다(`api.py:681-693`, `approval_delivery.py`). 첨부 승인은 실행을 시작한 로그인 세션에서만 볼 수 있고(`Delivery.show`), 승인도 그 세션만 할 수 있으며(`Delivery.authorize`, 403), 업로드 행도 같은 세션 해시로만 읽습니다(`runtime.py:1517-1530`). 승인한 바이트의 지문은 실행 직전 다시 읽은 업로드와 대조합니다(`Attachment.check`). 다른 세션에서 승인을 재사용하는 경로와, 카드를 받지 않은 세션의 승인(409)도 막혀 있습니다. 첨부가 아닌 승인은 같은 사용자의 다른 세션이 카드 전체를 받은 경우 승인할 수 있으며, 이는 설계대로입니다.

거절하면 실행 자체가 끝나므로(`runtime.py:1821`의 예외 처리) 거절 뒤 남은 `reviewed_upload`·`reviewed_transcript`가 다음 승인에 섞이는 경로는 없습니다.

### 등록 폴더 가져오기

직접 가져오기 경로와 도우미의 두 승인이 같은 `label_input()`을 씁니다. 역할, 등록 이름 중복, 프로젝트 경로 분리, 폴더 식별값을 같은 함수에서 확인하고, 도우미는 그 폴더 수정 번호를 실행 때 `approved_folders`로 다시 대조합니다(`operation_preview.py:221-234`). 파일은 `fwalk`와 디렉터리 기술자로 읽어 승인한 경로 밖으로 나가지 않습니다.

- 참고: 이 변경 전에 등록됐지만 아직 한 번도 이름표를 가져오지 않은 폴더는 처음 쓸 때 식별값을 기록합니다(`inspection_folders.py:222-225`). 그 사이 폴더가 바뀌었으면 알아채지 못합니다. 설치 파일에서 옮겨 온 등록은 이전 시점에 기록하므로 해당되지 않습니다.
- 시험 의미 변화: `546d9de28`은 `test_assistant_data_boundary.py:263`의 `unavailable` 경우를 "설치 파일에 없는 등록"에서 "폴더 자체가 없어짐"으로 바꿨습니다. 이전 도우미는 설치 파일에 없는 등록 폴더를 거절했지만 직접 가져오기는 이미 받아들이고 있었습니다. 이제 둘이 같아졌습니다. 의도된 변경이며 관리자만 폴더를 등록할 수 있다는 조건은 그대로입니다.

### AW-4 · 경미 · `cb359004a` (+ `3da1804f9`) · 리더의 결과를 연 적이 없으면 도우미의 전사 확정 승인이 항상 실패

- 근거: `3da1804f9`의 `transcript_preview.preview()`(`backend/assistant/transcript_preview.py:55-80`)는 승인 카드를 만들 때 리더의 `/results`를 읽습니다. 리더의 결과를 처음 읽으면 서버가 프로젝트 상태를 기록해 프로젝트 수정 번호(`routes._approval_revision`, 상태 전체의 해시)가 바뀝니다. 카드의 수정 번호는 그보다 먼저 `get_project`에서 잡히므로(`runtime.py:1604-1606`), 승인 뒤 다시 읽은 수정 번호와 달라 `runtime.py:1662` 이하에서 사유 없는 412("요청을 수행할 수 없어 중단했습니다.")로 끝납니다.
- `cb359004a`가 실행 첫 단계의 자동 결과 읽기(`model_results`)를 없애기 전에는 그 읽기가 먼저 상태를 기록해 이 문제가 드러나지 않았습니다. 개발 서버에서 `test_assistant_transcript_preview.py`를 커밋별로 돌린 결과 `3da1804f9`·`b251dd28c`·`e1f37c490`은 6건 통과, `cb359004a`·`b95e46cc5`·HEAD는 3건 실패였습니다. 같은 서버에서 결과를 처음 읽기 전후의 프로젝트 ETag가 다르고 두 번째 읽기부터는 같음을 확인했습니다.
- 영향: 불량 통과는 없습니다(거절 쪽). 다만 결과를 열지 않은 새 리더에서는 전사 확정을 도우미로 할 수 없고 사유도 보이지 않습니다. 또 `cb359004a`가 피하려던 "읽기만 하는 단계에서 결과를 처음 열어 상태를 바꾸는 일"이 승인 전 카드 만들기에서 그대로 일어납니다.
- 실패 시험: `backend/tests/test_assistant_transcript_preview.py::test_only_the_complete_live_card_reveals_the_draft_and_grants_approval`, `backend/tests/test_assistant_transcript_preview.py::test_never_accept_an_unseen_draft[before_dispatch]`, `backend/tests/test_assistant_transcript_preview.py::test_never_accept_an_unseen_draft[in_transaction]`. 기존 시험이 이미 결함을 드러내므로 예상 실패 시험을 따로 더하지 않았습니다.

## 3. 약해진 시험

삭제된 시험, 더해진 건너뛰기, 지워진 단언은 없습니다. 바뀐 시험·시험 보조 62개 파일의 삭제 줄을 모두 대조했습니다. 다만 위 AW-4 때문에 이 범위에서 바꾼 시험 3건이 HEAD에서 실패하며, 작성자가 `cb359004a` 이후 이 파일을 다시 돌리지 않은 것으로 보입니다.

| 커밋 | 위치 | 내용 | 판단 |
| --- | --- | --- | --- |
| `fad4717a8` | `web/e2e-team/photo-work.spec.ts:685-768` | 시험 제한 420초 → 1,440초, 학습 한 번의 대기 170초 → 진행 중이면 최대 680초 | 대기 연장. 2분 안에 단계·회차가 전진할 때만 더 기다리고 멈추면 170초에 실패합니다. 작업 기록상 조정자의 승인을 받았습니다 |
| `546d9de28` | `backend/tests/test_assistant_data_boundary.py:263` | `unavailable` 경우의 조건 변경 | 위 2절. 제품 동작 변경을 반영한 것입니다 |
| `8fb6228e6` | `web/src/domain/comparePhotos.test.ts:104` | 시험 이름만 바뀜 | 단언은 같습니다 |
| `294f91fd1` | `web/e2e-http/journey.spec.ts:732-800` | 재전송 시험을 CDP로 응답만 끊도록 바꾸고 경우를 하나 더함 | 강화 |
| `e1f37c490` | `web/e2e-http/model-selection.spec.ts:21-35` | 세 번째 학습을 선택 뒤로 옮김 | 강화 (선택 유지까지 확인) |
| `ef814d201` | `web/src/assistant/sync.test.ts:265-271` | `model_results`의 무효화 목록에 모델 목록 추가 | 제품 변경 반영 |

## 4. 수치 표시

- 결과 카드의 두 수(불량을 양품으로 오분류, 저장한 판정 기준에서 놓친 불량)는 서버의 같은 평가에서 읽습니다. 서버 `classification_assessment.facts()`가 오분류를 저장된 예측 행에서 세고, 도우미 요약(`runtime.py:373-377`), 화면(`modelSummary.ts`, `ReviewView.tsx:709-720`)은 `놓친 불량 ≤ 오분류 ≤ 불량`이 아니면 수를 보이지 않고 "확인하지 못했습니다"로 바꿉니다.
- 모델 비교: 서버가 저장된 사진별 판단으로 오분류를 다시 세고 `missed`·`wrong`·사진 수가 맞을 때만 덧붙입니다(`training_options.py:823-856`). 화면(`classificationCounts`)도 같은 조건을 다시 확인합니다. 이전 비교 기록은 캐시 키가 달라 다시 계산되며, 조건을 맞추지 못한 기록은 두 수 모두 "미측정"과 "비교 근거 없음"으로 표시합니다. 보수적입니다. 오분류가 있으면 '최소' 강조를 하지 않습니다.
- 보고서: 검증 줄의 오분류는 같은 평가의 수일 때만 쓰고 아니면 "미측정"입니다(`report_tables.py:378-388`). 표지에서 오분류가 있고 놓친 불량이 0이면 "모두 재검으로 보냅니다"를 함께 적습니다.
- 기준값 미리 보기의 오분류는 화면에 온 검증 사진 전체에서 다시 세고, 사진이 일부만 왔으면 "미측정"입니다(`ThresholdPreview.tsx:238-252`).
- 이상 점수: 기준과 반올림 표기가 같으면 넷째 자리까지 보이고, 넷째 자리도 같으면 "반올림 전 기준 미만/초과/같음"을 붙입니다(`anomaly.ts:135-166`). 반올림 때문에 기준을 넘은 점수가 기준과 같아 보이는 경우가 없어졌습니다.

이 범위에서 수치와 실제 기록이 어긋나는 표시는 위 AW-2 말고는 찾지 못했습니다.

## 5. 다른 화면과 용어

### AW-3 · 경미 · `7c6b56085` · 승인 카드의 시드 이름이 용어집과 다름

- 근거: `backend/assistant/approval_labels.py:60`의 `"seed": "난수 시작값"`. 용어집(`web/src/messages.ts:28`)과 모든 화면(`messages.ts:3420`, `messages.synthetic.ts:79`, `messages.enhancement.ts:190`)은 `무작위 시작값`입니다.
- 시험: `test_review_astra_walk_2026_12_19.py::test_approval_card_labels_use_the_glossary_name_for_the_seed`.

### AW-5 · 경미 · 소유자 결정 · `사용 중인 리더`

`51093dd96`·`dcde995cd`에서 `사용 중인 리더`가 `messages.reading.ts`에서 2곳 → 10곳, `task_preview.py`에 3곳으로 늘었습니다. 용어집은 `운영 모델 ← 사용 중인 모델`로 정했지만 리더에 대한 이름은 정하지 않았습니다. 이전부터 쓰던 말이므로 결함으로 보지 않았습니다. 리더도 `운영 리더`로 부를지 소유자가 정하는 것이 좋습니다.

화면 회귀: 바뀐 화면 파일을 모두 읽었고, 판정·권한과 관계없는 배치·안내 변경 외에 다른 화면의 동작을 바꾸는 부분은 찾지 못했습니다. 브라우저 시험 결과는 아래 실행 기록에 있습니다.

## 6. 실행 기록

개발 서버의 이 브랜치 작업 사본(HEAD `94fadc3bb`, 범위 끝 `1a988e892`에 이 검토의 시험과 보고서만 더함)에서 이 범위가 바꾼 시험 파일과 새 시험 파일을 돌렸습니다. 전체 시험은 돌리지 않았습니다. H100 서버에서는 아무것도 실행하지 않았습니다.

| 시험 | 대상 | 통과 | 건너뜀 | 예상 실패 | 실패 |
| --- | --- | ---: | ---: | ---: | ---: |
| 백엔드 pytest, 4개 분할 | 범위에서 바뀐 시험 파일 20개 + `test_review_astra_walk_2026_12_19.py` | 414 | 5 | 3 | 3 |
| 웹 단위 시험(vitest) | 범위에서 바뀐 시험 파일 15개 | 488 | 0 | — | 0 |
| 가짜 서버 브라우저(`playwright.config.ts`) | `admin-setup`, `reading`, `review-state`, `review-steady`, `train` | 57 | 0 | — | 0 |
| 실제 백엔드 브라우저(`playwright.http.config.ts`) | 바뀐 명세 11개 | 114 | 0 | — | 0 |
| 도우미 브라우저(`playwright.assistant.config.ts`) | `editor-layout`, `journey` | 25 | 0 | — | 0 |
| 팀 서버 브라우저(`playwright.team.config.ts`) | 바뀐 명세 6개, 이 검토가 띄운 CPU 임시 팀 서버 | 33 | 0 | — | 4 |

- 예상 실패 3건은 이 검토가 더한 AW-1, AW-2, AW-3이며 모두 엄격한 예상 실패로 실패했습니다.
- 백엔드 실패 3건은 모두 AW-4입니다: `backend/tests/test_assistant_transcript_preview.py::test_only_the_complete_live_card_reveals_the_draft_and_grants_approval`, `backend/tests/test_assistant_transcript_preview.py::test_never_accept_an_unseen_draft[before_dispatch]`, `backend/tests/test_assistant_transcript_preview.py::test_never_accept_an_unseen_draft[in_transaction]`.
- 백엔드 건너뜀 5건은 시험 파일에 이 범위 이전부터 있던 건너뛰기 조건에 따른 것입니다. 이 범위가 더한 건너뛰기는 없습니다(3절).
- 팀 서버 브라우저 시험은 이 브랜치의 웹을 팀 설치와 같은 방식(`VITE_API=http VITE_TEAM_AUTH=1`)으로 빌드하고, 개발 폴더의 임시 폴더에 데이터 폴더·시험용 인증서·시험 관리자를 새로 만든 CPU 팀 서버(루프백 HTTPS)에 돌렸습니다. 운영 중인 시연 서비스와 그 데이터 폴더는 쓰지 않았습니다. 실패 4건은 모두 이 범위와 관계없는 것으로 판단했습니다.
  - `web/e2e-team/admin-setup.spec.ts:439` **관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다**: 등록 가능한 경로가 없는 서버를 전제로 "등록할 수 있는 경로가 없어"를 기대합니다. 임시 서버에는 허용 경로(`MODU_INSPECTION_ROOTS`)를 주었으므로 환경 차이입니다. 이 단언은 범위 이전 커밋 `ebaa7a78a`에서 들어왔습니다.
  - `web/e2e-team/admin-setup.spec.ts:914` **로그인 방식 조회와 계정 등록 방식을 구별하고 사내 계정 안내를 다시 연다**: 사내 계정 로그인(SSO)을 설정한 서버를 전제로 `사내 계정으로 로그인` 단추를 기대합니다. 임시 서버에는 SSO가 없습니다. 이 단언은 범위 이전 커밋 `d0c3d3e63`에서 들어왔습니다.
  - `web/e2e-team/line-resume.spec.ts:11` **검사 방식이 다른 운영 모델 때문에 멈춘 라인 입력을 운영 현황에서 재개한다**: `page.goto: Page crashed`(브라우저 비정상 종료)였습니다. 같은 HEAD에서 다시 돌려 통과했습니다.
  - `web/e2e-team/second-check.spec.ts:63` **두 사람 확인: 검사 사진을 단축키로 한 장씩 이어서 확인하고, 다 보면 오늘로 돌아간다 › 검사자의 보고서도 새 학습이 아닌 화면에 표시된 운영 모델을 쓴다**: 이전 운영 모델의 `operatingEvidence.status`가 기대한 `no_evidence`가 아니라 `held`였습니다(`second-check.spec.ts:858`). HEAD에서 두 번, 범위 시작점 `ed1050b21`에서 한 번 같은 결과가 나와 범위 이전부터 있던 실패입니다. 이 범위는 `routes._operating_evidence`·`_evidence_view`를 바꾸지 않았습니다. 두 상태 모두 합격 후보를 사람이 확인하는 쪽이라(`report_cover.py:506`) 불량 통과와는 관계없지만, 시험의 기대와 서버 중 어느 쪽이 맞는지는 소유자가 확인해야 합니다.
- 서버 부하는 시험 시작 때 40 미만이었습니다. 팀 서버 시험은 부하가 40을 넘는 동안 기다렸다가 시작했습니다. 이 검토가 시작한 백엔드 분할, 브라우저, 보조 웹 서버, 임시 팀 서버는 모두 끝났음을 확인했습니다.

## 7. 남은 일

- AW-1: 라인 사진을 두 사람 확인에 넣는 판정 담당 작업(첫 여정 14). 소유자 결정 필요. 첫 여정 11·22도 같은 작업에 걸려 있습니다.
- AW-4: 카드의 수정 번호를 `/results` 읽기 뒤에 잡거나, 전사 카드가 상태를 바꾸지 않는 읽기만 쓰도록 고친 뒤 `test_assistant_transcript_preview.py`를 다시 돌립니다.
- AW-2, AW-3: `7c6b56085`의 경미 수정. 고치면 해당 예상 실패 시험의 표시를 지웁니다.
- AW-5: 리더의 이름.
- 팀 서버 시험 `second-check.spec.ts:63`의 `operatingEvidence.status`(`no_evidence` 기대, `held` 응답)는 범위 이전부터 실패합니다. 시험 기대와 서버 중 어느 쪽을 고칠지 소유자가 정해야 합니다. `admin-setup.spec.ts:439`·`:914`는 허용 경로가 없고 SSO가 설정된 팀 시험 설치에서 다시 확인해야 합니다.
- 이 검토는 서버 전체 시험과 웹 전체 시험을 돌리지 않았습니다. 작업 기록대로 이 범위는 전체 시험을 거치지 않았으므로 병합 전에 전체 시험이 필요합니다.

## 후속 조치 (`JaeHongChoe/astra-walk-fixes`)

- AW-1: 기준 브랜치의 판정 재작성(`cd6d49c2c`)을 병합한 뒤 시험이 통과하므로 예상 실패 표시를 지웠습니다. 라인 사진의 합격은 두 번째 사람이 동의하기 전에는 라인에 답하지 않습니다.
- AW-2, AW-3: 고쳤고 예상 실패 표시를 지웠습니다. 부분 변경 도구는 보내지 않은 값을 표시하지 않고, 경로가 기본값을 저장하는 도구는 그 값을 기본값과 같다고 표시합니다. 새 중첩 항목은 두 목록 중 하나로 분류해야 구조 시험을 통과합니다.
- AW-4: 결과를 읽을 때 기록되는 값은 승인 판(revision)에서 뺐고, 리더 결과 읽기는 저장 상태를 바꾸지 않습니다. 남은 412는 바뀐 항목을 이름으로 알립니다. 판은 도구별로 좁히지 않고 프로젝트의 항목별 요약을 묶은 것입니다.
- AW-5: 문자 읽기에서 지정한 리더를 `운영 리더`로 통일하고 용어집에 더했습니다.
- `second-check.spec.ts:63`: 시험 쪽 결함이었습니다. 이 기대는 독립 검증 불량이 부족한 분류 모델을 `held`로 보이게 한 변경보다 먼저 쓰였으므로, 시험이 `held`와 화면의 보류 표시를 확인하도록 고쳤습니다.
