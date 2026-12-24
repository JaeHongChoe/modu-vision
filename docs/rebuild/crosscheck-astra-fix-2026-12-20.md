# 첫 여정 수정 교차 검토 · 2026-12-20

**병합을 보류하십시오.** 주요 7건과 경미 7건을 재현했습니다. 승인 대기 중 사진이 바뀌어도 새 사진에 작업이 적용되고, 운영 리더로 지정한다고 승인한 리더가 지정되지 않은 채 저장될 수 있습니다. 라인 두 사람 확인은 100%에서 정상입니다. 0%에서는 한 사람의 합격을 그대로 답합니다. 모든 라인 합격에 두 사람이 필요하다는 이번 지시와 기존 표본 규칙의 차이를 먼저 확정해야 합니다.

검토 대상은 제품 코드 `94de52ba0`입니다. `6bd1b2f86..94de52ba0 --not rebuild/web-simple`에서 병합을 뺀 수정 14개와 병합 2개만 대조했습니다. 기존 다듬기 작업 전체를 재평가하지 않았습니다. 아래는 이번 승인 조건을 실제 경로가 만족하는지에 대한 결과입니다. 수정 전부터 있던 경로도 포함하므로 14건 모두가 새로 생긴 회귀라는 뜻은 아닙니다. 제품과 기존 시험은 변경하지 않았습니다.

## 주요 결함 7건

시험 위치는 `backend/tests/test_crosscheck_astra_fix_2026_12_20.py`의 줄 번호입니다. 제품 경로 중 `api/v2`와 `assistant`는 `backend/` 아래입니다.

| 번호 | 재현 결과 | 근거와 시험 |
| --- | --- | --- |
| XG-1 | 0%에서 라인 사진을 한 사람이 합격 처리한 직후 같은 요청 키로 재전송하자 HTTP 200, `합격`, `operator_decision`이 돌아왔습니다. 이번 지시의 전수 확인 기준으로 주요입니다. | `api/v2/line_inference.py:847-855,904-905`, 시험 39행의 0% 사례. 아래 AW-1 참조 |
| XG-2 | 사진 한 장에 붙은 선택 태그를 다른 세션이 다른 사진으로 옮겼습니다. 선택 수는 한 장으로 같습니다. `apply_photo_info`는 새 사진에 승인 태그를 붙였고 `assign_photos`도 새 사진에 담당자를 지정했습니다. 두 실행 모두 완료됐습니다. | `assistant/write_preview.py:96-115,247-278`에서 검색 결과의 수만 대조합니다. `api/v2/photo_tags.py:563-581`은 선택 수정 번호가 있을 때만 대조합니다. `exclude_photos`와 달리 두 도구는 이 번호를 요구하지 않습니다. 시험 106, 377행 |
| XG-3 | 목표 미검률 2%와 확인으로 보낼 양품 비율 25%를 각각 초기화했습니다. 요청은 `null`, 카드의 실행값은 두 건 모두 ‘없음’, 저장값은 각각 5%, 10%였습니다. 상단 변경 요약은 초기화 비율을 맞게 표시하지만 하단 실행값은 기본값과 다르다고 표시합니다. | `assistant/approval_values.py:107-112,208-214`, `api/v2/routes.py:630-643`, `web/src/assistant/projectChanges.ts:22-28`, `web/src/assistant/RunTimeline.tsx:633-643`. 시험 140행의 두 사례 |
| XG-9 | 카드에는 새 리더를 운영 리더로 지정한다고 나옵니다. 최종 조회 직후 다른 세션이 먼저 리더를 만들면 먼저 만든 쪽이 운영 리더가 됩니다. 승인한 리더도 저장돼 총 두 개가 되며 도우미는 성공으로 끝납니다. | `assistant/task_preview.py:73-84`, `assistant/runtime.py:1675-1691,1739-1742`, `api/v2/ocr_family.py:320-339`. 저장 시 사진과 전사는 대조하지만 운영 리더 유무는 새로 판단합니다. 시험 238행에서 엔진 로딩만 대체하고 두 번째 세션의 실제 생성 요청을 끼워 넣었습니다. |
| XG-12 | 한 사진의 카메라를 ‘앞면’으로 바꾸는 승인 대기 중 다른 세션이 ‘뒷면’을 저장했습니다. 이후 승인이 그대로 ‘앞면’으로 덮어썼습니다. 승인 대상인 현재 값의 동시 변경을 보호하지 못합니다. | `api/v2/store.py:90-95`의 사진·작업 기록에 별도 `photo_info` 표는 없습니다. `assistant/write_preview.py:247-265`도 기존 카메라 값을 읽지 않고 `api/v2/photo_tags.py:679-695`에서 바로 씁니다. 시험 301행 |
| XG-13 | 사진 한 장의 담당자를 해제하고 도우미로 되돌렸습니다. 묶음 번호와 되돌린다는 안내만 승인받고 실제로는 카드에 없던 사진에 이전 담당자를 다시 지정했습니다. | `assistant/write_preview.py:266-269`, `api/v2/photo_work.py:157-177`. 복원할 사람과 사진은 저장 단계에만 읽습니다. 시험 317행 |
| XG-14 | 붙일 태그 목록에 ‘가’와 ‘나’ 사이 공백이 두 칸인 값과 한 칸인 값을 함께 보냈습니다. 카드와 요청에는 두 항목이 있고 저장 후에는 ‘가 나’ 하나입니다. | `assistant/write_preview.py:252-256`, `assistant/approval_values.py:182-196,237-286`, `api/v2/photo_tags.py:83-90,650-652,662-663`. 공백 정리와 중복 제거가 카드 작성 뒤에 일어납니다. 시험 335행 |

### AW-1 판정 범위

원래 시험 `backend/tests/test_review_astra_walk_2026_12_19.py:19-43`은 비율을 100%로 정합니다. 마지막 단언은 모든 409와 합격 이외의 응답을 허용합니다. 거절 사유, 재검 유지, 같은 사람 거절, 다른 사람 동의 후 합격은 확인하지 않습니다.

같은 모델 응답과 사진으로 독립 시험을 실행했습니다. 100%에서 첫 확인 뒤 동일 판정 번호로 HTTP 200, `재검`, `second_check_pending`이 돌아왔습니다. 같은 사람이 다시 확인하면 409 `second_check_same_person`이고 재전송은 계속 재검입니다. 다른 검사자가 동의한 뒤에만 같은 번호로 합격을 답했습니다. 따라서 원래 시험이 100%에서 통과한 이유는 실제 대기 처리입니다.

`docs/manual/administrator.md:154`와 `backend/tests/test_crosscheck_paths.py:1216-1248`은 라인도 다른 사진처럼 표본을 뽑는다고 정합니다. 이 규칙이라면 0%의 즉시 합격은 설계대로입니다. 이번 지시대로 모든 라인 합격을 두 사람이 확인해야 한다면 XG-1이 남습니다. 두 병합에서 더 느슨한 쪽을 고른 흔적은 없습니다.

## 경미한 결함 7건

| 번호 | 재현 결과 | 근거와 시험 |
| --- | --- | --- |
| XG-4 | 현장 표본 확인 기한 48시간을 유지하면서 비율을 5%에서 10%로 바꾸고 양품 확인 비율을 12%로 바꾸는 묶음입니다. 직접 저장과 복구는 성공하지만 도우미는 카드 전에 422 `assistant_setting_unavailable`로 중단합니다. | `api/v2/access.py:148`의 관리 항목에 있는 `fieldSettings`가 `assistant/runtime.py:1152-1155,1452-1456`의 현재 설정에 없습니다. 이 검사를 통과해도 960-964행은 `api/v2/routes.py:569-578`이 요구하는 정책용 If-Match를 보내지 않습니다. 시험 150행 |
| XG-5 | 프로젝트 이름만 변경하려는 승인도 다른 세션에서 두 사람 확인 비율을 바꾸거나 이전 학습의 상태를 조회하면 412로 중단합니다. 전자는 ‘현장 확인 설정, 접근 권한’, 후자는 ‘모델과 작업 기록’이라고 나옵니다. 실제 권한은 변경되지 않았습니다. | `api/v2/approval_revision.py:16-48,62-71`은 전체 상태를 묶고 감사 기록도 접근 권한에 포함합니다. `api/v2/access.py:310-314`, `api/v2/routes.py:2399-2407,2422-2441`, `assistant/runtime.py:1683-1689`. 시험 178, 351행. 조회 시험은 학습 엔진의 종료 응답만 대체했습니다. |
| XG-6 | 두 사람 확인 비율을 100%로 바꾸는 카드 대기 중 다른 세션이 33%를 저장했습니다. 33%는 보존됐지만 412에는 ‘확인한 프로젝트나 설정이 바뀌어 저장하지 않았습니다’만 나오며 바뀐 항목을 알 수 없습니다. | `assistant/runtime.py:1695-1718,1094-1105`의 도구별 거절이 항목 비교보다 먼저 실행됩니다. `assistant/settings_preview.py:17,128-131`, `assistant/write_preview.py:27`도 포괄 문구입니다. 시험 192행 |
| XG-7 | 첫 프로젝트 삭제 카드를 거절해도 결정 기록에 `removal_revision` 표, 수정 번호 한 행과 삽입·변경·삭제 트리거 세 개가 남습니다. | `api/v2/project_removal.py:58-65,69-74,87-91`, 시험 206행. 결정 기록 자체를 먼저 열어 초기화 영향을 분리했습니다. |
| XG-8 | 식별값이 없는 이전 등록 상태에서 이름표 가져오기 미리 보기를 거절해도 입력 폴더 식별값이 저장됩니다. | `assistant/label_preview.py:18-29`, `api/v2/inspection_folders.py:223-228`. 시험 222행에서 임시 등록의 식별값만 지워 이전 형식을 재현했습니다. |
| XG-10 | 사진 정보 카드만 열고 거절해도 사진 목록 저장소에 `excluded_photos`, `photo_assign`, `photo_assignment_undo` 표가 새로 생깁니다. | `assistant/write_preview.py:96-109`, `api/v2/photo_work.py:42-62`, `api/v2/photo_tags.py:226-230`. 시험 265행 |
| XG-11 | 승인 미리 보기 헤더를 붙여 프로젝트를 한 번 조회하면 종료된 학습의 저장 상태가 실행 중에서 실패로 바뀌고 오류와 실패 원인도 기록됩니다. | `api/v2/routes.py:417-431,2399-2407`, `api/v2/training_history.py:251-265`. 시험 281행에서 엔진의 실패 응답만 대체했습니다. |

## 병합 대조

두 부모를 다시 병합한 결과와 실제 병합을 `git show --remerge-diff`로 비교했습니다. `9bec5c567`의 충돌은 아래 7개입니다. `fc14bb53b`는 충돌과 수동 해소 차이가 모두 없습니다. 각 병합의 기준 부모와 판정·권한 파일도 대조했습니다. 최종 `line_inference.py`, `decision_records.py`, `access.py`, `designation.py`, `review_claims.py`, `verdict.py`는 기준 `464a635ec`와 같습니다.

| 충돌 파일 | 판정 |
| --- | --- |
| `backend/api/v2/training_options.py:1492-1501` | 유지. 재계산 불가 시 저장 미검 수와 미대조 수를 유지하고 같은 평가로 확인한 경우에만 오분류 수를 붙입니다. |
| `docs/manual/administrator.md:486` | 유지. 응답의 부품 번호가 요청과 일치할 때만 합격을 사용합니다. |
| `web/src/messages.line.ts:862-877` | 유지. 현장 확인 묶음 대신 서버가 되돌려 준 부품 번호를 직접 대조합니다. 사진 해시·프로젝트·모델·기한 대조가 남고 불일치 합격은 재검입니다. |
| `web/src/domain/inspection.ts:345-358` | 유지. 의견 차이·되돌림·이전 기록을 우선하고 나머지에는 사진별 재검 사유를 씁니다. |
| `web/src/domain/training.ts:586-592` | 유지. 재계산 불가 문구와 오분류 수를 함께 표시합니다. |
| `web/src/messages.operation.ts:146-149` | 유지. 오분류 수 용어와 저장된 시험 결과로 판단한 사유를 함께 남겼습니다. |
| `web/src/screens/inspection/LineReview.tsx:21-22,263,310` | 유지. 시각과 입력 시간대 표시를 모두 사용합니다. 판정과 권한 검사는 바뀌지 않았습니다. |

## 수정 커밋과 시험의 의미

| 커밋 | 판정과 근거 |
| --- | --- |
| `9c5d44772` | AW-2·3 단언을 그대로 두고 예상 실패를 해제했습니다. 생략한 중첩 기본값과 용어집 규칙은 카드 생성 함수에서 맞습니다. `test_assistant_write_values.py:322-397`의 추가 검사는 기본값이 있는 객체 경로를 분류합니다. 이미 분류한 객체에 필드를 더하면 그 분류를 물려받고, 기본값이 없는 새 객체나 저장 단계 자체를 검증하지 않습니다. 원래 AW-2 사례는 목표 비율도 빠져 실제 저장할 수 없습니다. XG-4에서 유효한 요청으로 확인했습니다. |
| `a5d5466e1` | AW-4 검사 추가. 기존 전사 시험은 그대로입니다. `test_review_astra_walk_2026_12_19.py:81-120`은 결과 읽기 기록 네 가지를 제외하는지 확인합니다. 프로젝트 전체를 묶고 바뀐 값 대신 범주명을 허용하므로 XG-5·6을 잡지 못합니다. 기존 단언을 약화하지는 않았습니다. |
| `a4ef8309c` | AW-5에 맞춘 용어 변경입니다. 리더 미리 보기·타임라인·브라우저의 지정 유지 검사를 보존했습니다. 용어집은 `web/src/messages.ts:28-32`입니다. |
| `f54d4f146` | 저장 평가가 있고 독립 확인이 부족하면 보류입니다. `routes.py:2735-2769`에 맞춰 `second-check.spec.ts:860-863`에서 기존 운영 모델 번호와 보류 상태·화면을 함께 확인합니다. 합격 허용으로 완화하지 않았습니다. |
| `2991576e4` | 시험 변경 없음. 안내 문구와 미리 보기의 사용하지 않는 클래스 이름만 정리했습니다. |
| `a746fbb28` | 시험 변경 없음. 사전 학습 없이 시작하면 운영 지정이 제한된다는 확인 항목을 카드에 넣었습니다. |
| `8acfae1d5` | 강화. `test_assistant_project_removal.py:29-56`에서 전체 카드를 받지 못한 세션의 409를 추가하고, 받은 두 세션이 동시에 승인해도 한 번만 삭제되는지 유지합니다. |
| `30d9830f8` | AW-5에 맞게 `reading.spec.ts:198`에서 새로 만든 리더가 운영 리더라는 문장까지 확인합니다. |
| `4daf12125` | 강화. `evaluation-figures.spec.ts:172-179`에서 같은 평가의 오분류 수가 있으면 그 수와 놓친 불량을 정확히 확인하고 미측정도 구분합니다. |
| `9bacfc8ba` | `region.spec.ts:333-341`에서 문자열 일치 범위는 넓어졌습니다. 검사 영역과 저장 평가의 관계는 그대로 확인합니다. 선택적 오분류 문구의 숫자 자체는 확인하지 않으며 그 검사는 앞 행이 담당합니다. |
| `d7fd13375` | 빈 목록과 기본값 모두 ‘없음’인지 검사하고 생략한 값이 변경처럼 보이지 않는지 추가 확인합니다. `data-readiness.spec.ts:36`은 머리말 위치 제약을 완화했지만 검사 유형 문구 검사는 유지합니다. |
| `a459fe17d` | `roles.spec.ts:513-530`에서 허용되지 않는 10% 대신 2%로 같은 충돌과 입력 보존을 검증합니다(`store.py:256-262`). `photo-work.spec.ts:728`은 평가 전용 학습에 운영 지정 불가 확인을 명시합니다(`routes.py:1989-2009`). 이 시험은 확인 누락 시 거절 자체를 검사하지 않습니다. |
| `778d8d17f` | AW-1 단언은 변경하지 않았습니다. 100%에서 예상 실패 해제는 타당합니다. 모든 비율을 대상으로 한 종결 근거로는 부족합니다. 부품 직접 확인 값도 카드에 표시합니다. |
| `94de52ba0` | `operation-reentry.spec.ts:161,173`의 보임·사라짐 단언을 부품 단위에 맞췄습니다. 높이 변경과 별개이며 놓친 불량 한 개의 확인을 유지합니다. |

## 검증 범위

- `assistant/route_policy.py:69-146`의 승인 대상 74개에 대해 기존 전체 목록 시험이 요청 필드, 목록 원소, 기본값, 카드 변조, 전달 세션을 대조했습니다. 이 시험은 합성 요청으로 카드와 전달 직전의 요청을 비교합니다. 모든 도구를 실제 저장까지 74종 각각 실행한 것은 아닙니다. 실저장 검증은 위 재현과 아래 경로별 시험에 한정했습니다.
- 일반 카드는 같은 사용자라도 받지 않은 세션에서 409이고 전체를 받은 다른 세션은 승인할 수 있습니다. 첨부는 업로드 세션 외에는 403입니다. 동시 삭제는 한 번만 성공했습니다. 만료 후 재승인과 거절 후 실행도 차단됐습니다. 관련 설정 변경의 저장 거절과 무관한 변경에 대한 과도한 거절은 구분했습니다.
- 전사 확정 카드에 쓰는 리더 결과 읽기는 `routes.py:2815-2820`에서 결과를 다시 저장하지 않습니다. 기존 전사 시험 파일은 수정 범위 시작점과 동일합니다. 남은 사전 기록은 XG-7·8·10·11입니다. 전체 읽기 경로에 캐시나 최근 열기 기록이 전혀 없다고 단정할 수는 없습니다.
- AW-3의 ‘무작위 시작값’과 AW-5의 ‘운영 리더’는 `assistant/approval_labels.py:60`, `assistant/task_preview.py:73-84`, `web/src/messages.reading.ts:162-169`에서 용어집과 일치합니다. 화면에만 있는 결함은 확인하지 못했습니다. 브라우저, 웹 단위 시험, 전체 백엔드 시험은 실행하지 않았습니다.

## 개발 서버 실행 기록

실행 HEAD는 `e1a3e5f8753ecbfac87a20e2f34045e84d35ccc7`입니다. 검토 대상에서 새 시험 파일만 추가한 상태입니다. 아래 결과는 CPU에서 파일별로 실행한 최종 pytest 결과입니다.

| 파일 | 통과 | 건너뜀 | 엄격한 예상 실패 | 실패 |
| --- | ---: | ---: | ---: | ---: |
| `test_crosscheck_astra_fix_2026_12_20.py` | 2 | 0 | 17 | 0 |
| `test_assistant_transcript_preview.py` | 6 | 0 | 0 | 0 |
| `test_assistant_write_values.py` | 16 | 0 | 0 | 0 |
| `test_assistant_reading_preview.py` | 7 | 0 | 0 | 0 |
| `test_assistant_project_removal.py` | 14 | 0 | 0 | 0 |
| `test_review_astra_walk_2026_12_19.py` | 5 | 0 | 0 | 0 |
| **요청 6개 파일** | **50** | **0** | **17** | **0** |
| 추가 `test_assistant_approval_delivery.py` | 92 | 0 | 0 | 0 |
| 추가 `test_assistant_settings_preview.py` | 34 | 0 | 0 | 0 |
| **전체 8개 파일** | **176** | **0** | **17** | **0** |

예상 밖 통과와 오류는 0건입니다. 새 시험은 의도한 불일치 예외만 엄격한 예상 실패로 처리합니다. 준비 중 일반 단언 실패나 요청 오류는 실패로 남습니다. 먼저 제품 HEAD `94de52ba0`에 작성 중인 시험을 올려 `--runxfail`로 세 번 나눠 확인했습니다. 각각 통과 2·실패 9, 통과 0·실패 6, 통과 0·실패 2였으며 건너뜀은 없었습니다. 이때 실패한 17개와 최종 예상 실패 17개의 식별자가 같습니다.

```text
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_resend_requires_another_person[0]
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_filter_must_bind_identities_even_when_count_is_unchanged
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_filter_assignment_cannot_move_to_another_photo
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_reset_shows_the_value_actually_saved[missRateTarget-0.02-0.05-5%]
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_reset_shows_the_value_actually_saved[targetReviewShare-0.25-0.1-10%]
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_nested_partial_update_reaches_the_real_card
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_unrelated_write_does_not_refuse_a_rename
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_unrelated_job_read_does_not_refuse_a_rename
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_refusal_names_the_changed_setting
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_refused_removal_does_not_install_a_counter
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_refused_label_preview_does_not_pin_an_old_registration
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_reader_designation_is_bound_through_commit
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_preview_does_not_create_work_tables
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_project_preview_does_not_record_a_training_outcome
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_changed_camera_is_not_overwritten
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_assignment_undo_names_the_restored_assignee_and_photo
backend/tests/test_crosscheck_astra_fix_2026_12_20.py::test_normalized_tag_list_matches_storage
```

시작 전 개발 서버의 부하와 GPU 사용량을 확인했습니다. 시작한 pytest와 이를 기다린 셸은 모두 종료했습니다. 실행 종료 후 셸 목록과 작업 사본을 사용 중인 프로세스 목록이 모두 비었음을 확인하고 `mvr --drop`으로 이 작업 사본과 임시 폴더를 정리했습니다. 별도 서비스는 시작하지 않았습니다.
