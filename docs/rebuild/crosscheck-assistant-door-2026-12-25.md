# 승인 카드와 검사 합격 재검증 (2026-12-25)

**출시 보류를 권고합니다.** 검토 기준 `e495d9f26`에서 7건을 재현했습니다. 1–4번은 승인 뒤 사진 목록과 판정 기록에서 모두 재검이 합격으로 바뀌었습니다. 5–7번은 합격 기준이 완화됐습니다. 실제 불량품의 출하 여부는 측정하지 않았습니다. 제품 코드는 변경하지 않았습니다.

## 재검이 합격으로 바뀐 경우

**1. 치명적 — 양품 이름을 바꾸면 운영 모델이 놓친 불량이 집계에서 빠집니다.** 저장한 혼동행렬에서 오염 1장을 균열로 예측했습니다. 두 종류 모두 불량이던 시점에 모델이 합격시킨 사진 한 장을 추적했습니다. `rename_label(label=기존 이름, body.name=새 이름)` 카드로 균열→금, 오염→얼룩, 양품→균열, 균열→오염을 차례로 승인했습니다. 마지막 두 번에 저장 평가의 미검 수와 불량 수가 0/100 → 1/70 → 0/40으로, 사진이 합격 → 재검 → 합격으로 바뀌었습니다. 새 평가도 새 판정도 없었습니다. 카드는 이름과 사진 수, 새 이름도 양품으로 쓴다는 점만 알립니다. `assistant/write_preview.py:176`, `store.py:322`의 양품 별칭, `designation.py:390,986`의 분류표 해석, `pass_stops.py:367`의 보류 재계산이 연결됩니다. 합성한 저장 평가와 대역 예측을 사용했습니다.

**2–4번의 공통 조건**은 같은 사진을 다른 파일명으로 두 검사 A와 B에 넣고 두 검사를 마친 뒤 같은 사람이 A에서 불량을 확인하고 B에서 합격 의견을 기록한 경우입니다. A의 불량 때문에 B는 재검입니다. 아래 각 카드를 별도 프로젝트에서 승인한 뒤 B의 판정 변경 번호는 1 그대로였고 사진은 `REVIEW → OK`, 판정 기록은 재검 → 합격이었습니다. `pass_stops.py:395`는 같은 사진에 대한 다른 검사의 반대 의견을 다시 읽습니다.

| 순위 | 카드에서 한 일과 보이는 내용 | 다른 검사가 합격으로 바뀌는 지점 |
|---|---|---|
| 2 치명적 | A의 첫 영역을 불량으로 확인한 뒤 `review_region(index=0, body.decision=dismiss, body.evidenceHash=해당 영역 값)`. 카드에는 이 영역만 기록한다고 나옵니다. | `assistant/decision_preview.py:393–398`는 A의 합격이 끝나는지만 표시합니다. `inspection.py:2880`, `carried.py:720`에서 영역의 반대 의견이 사라집니다. |
| 3 치명적 | A의 불합격을 `undo_inspection(revision=1, policyRevision=A의 기준)`으로 되돌립니다. 카드에는 A의 불합격이 재검으로 돌아간다고 나옵니다. | `assistant/decision_preview.py:402–430`은 A만 계산합니다. 원래 재검이던 A에 남는 불량 의견이 없어 `verdicts.py:487`, `carried.py:720`에서 B의 보류 근거가 사라집니다. |
| 4 치명적 | A의 불합격 뒤 B의 합격 의견을 기록하고 A를 보관합니다. `delete_inspection(jid=A)` 카드에는 A의 건수와 삭제 범위가 나옵니다. | `assistant/operation_preview.py:122,161`은 연결되지 않은 불합격을 확인합니다. 사진을 아는 경우 `lifecycle.py:620`, `carried.py:477`에서 같은 사람이 나중에 B에 남긴 합격 의견이 삭제된 A의 불합격보다 우선합니다. |

## 기준이 완화된 경우

| 순위 | 재현과 확인 범위 | 코드 |
|---|---|---|
| 5 높음 | 이상 탐지에서 저장 기준 0.2, 보정 기본값 0.8인 모델을 두고 `patch_project(body.reviewThreshold=null)`을 승인했습니다. 카드에는 0.2 → 기본값이 나오고 다시 연 프로젝트에는 0.8이 나옵니다. 고정 기준이 없는 이전 형식의 모델로 확인했습니다. | `routes.py:281–286,322,3280`. 기본값을 계산할 때 임시 상태에서 설정값을 지워도 `_anomaly_data`가 저장 중인 0.2를 다시 읽습니다. `assistant/api.py:591`과 `assistant/settings_preview.py:207`이 같은 계산을 사용합니다. |
| 6 높음 | `patch_project(body.missRateTarget=0.05)` 카드에서 목표 미검률 1% → 5%를 승인했습니다. 저장값을 다시 읽어 동일한 가상 현장 근거(불량 100건, 미검 0건, 상한 4.824%)를 적용하자 `field_evidence.permission`이 보류에서 검증 통과로 바뀌었습니다. 현장 근거 조건만 비교했습니다. | `assistant/runtime.py:1595`, `routes.py:630,705`, `store.py:299`, `field_evidence.py:340`. 기본 상한 5%만 검사합니다. AD-7을 저장된 목표에도 적용한 결과입니다. |
| 7 높음 | 영역 분할과 이상 탐지에서 일반 `PATCH /projects/{id}`로 `reviewThreshold`를 0.5에서 0.6으로 바꾸면 각각 200이고 다시 읽어도 0.6입니다. 명시적인 0.6을 요청하는 도우미 카드는 거절됩니다. | `routes.py:560,655,713`. 기존 AD 보고서와 시험은 이 두 작업에서 일반 변경을 허용합니다. 이번 지시의 ‘모든 호출자’와 충돌하므로 적용 범위를 확정해야 합니다. |

코드 위치의 `assistant/`는 `backend/assistant/`, 경로를 생략한 판정 코드는 `backend/api/v2/` 기준입니다. 카드 설명은 응답과 `web/src/assistant/`의 표시 코드로 확인했습니다.

## 시험 근거

새 파일의 순위별 pytest 노드입니다. 각 시험은 최종 비교의 전용 예외에만 `xfail(strict=True, raises=...)`을 적용합니다.

1. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_renaming_labels_preserves_the_operating_models_miss`
2. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_region_dismissal_keeps_the_other_inspection_on_review`
3. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_undo_keeps_the_other_inspection_on_review`
4. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_deletion_keeps_the_other_inspection_on_review`
5. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_anomaly_reset_uses_calibration_without_the_override`
6. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_equal_field_evidence_never_qualifies_by_raising_the_target`
7. `backend/tests/test_crosscheck_assistant_door_2026_12_25.py::test_plain_project_edit_preserves_the_stricter_threshold`

개발 서버 `mvr`에서 대역 공급자와 시험용 자료만 사용했습니다. 다음 수치는 공유 서버의 기능 시험 결과입니다.

- 새 파일은 통과 0, 예상 실패 7, 실패 0, 건너뜀 0입니다. `-p no:mv_free_apps --runxfail`로 다시 실행하면 위 7건 모두 같은 최종 비교에서 실패했고 통과와 건너뜀은 0입니다.
- 기존 백엔드 6개 파일은 통과 98, 예상 실패 1, 실패 0, 건너뜀 0입니다. `backend/tests/` 아래 `test_assistant_approval_door_2026_12_24.py`, `test_first_card_after_training_2026_12_24.py`, `test_assistant_route_metadata.py`, `test_assistant_tool_disclosure.py`, `test_assistant_cards_match_writes_2026_12_22.py`, `test_assistant_reads_change_nothing_2026_12_22.py`를 실행했습니다. 기존 예상 실패는 `backend/tests/test_assistant_approval_door_2026_12_24.py::test_the_card_of_a_bulk_change_counts_the_missed_defects`(AD-6)입니다.
- `web/src/assistant/`의 `approvalDoor.test.ts`, `ownPage.test.ts`, `RunTimeline.test.ts`, `sync.test.ts`는 두 번 실행했고 최종 집계는 통과 185, 예상 실패 1(AD-9), 실패 0, 건너뜀 0입니다. 첫 실행은 성공했으나 렌더링 경고로 요약이 잘려 집계는 두 번째 실행에서 `--silent`로 확인했습니다.

- `web/e2e/crosscheck-review-guard.spec.ts`에서 `400 ms` 두 건을 Chromium으로 실행했습니다. 통과 2, 실패 0, 건너뜀 0입니다. 사진이 있는 불합격 카드와 사진 없는 카드 모두 첫 0.4초의 승인을 받지 않았습니다. `RunTimeline.tsx:697,810`의 공통 승인 단추를 확인했습니다. 모든 도구의 카드를 각각 눌러 보지는 않았습니다.

## 그 밖의 확인

- `assistant/route_policy.py:78,160,214`와 `assistant/runtime.py:1376,1721–1919`를 대조했습니다. 도구 영역과 별칭은 표시 범위를 바꾸며 같은 등록 항목으로 실행합니다. 프로젝트별 쓰기는 `sensitive_target`을 거칩니다. 프로젝트 생성과 서버 GPU 설정은 별도 처리합니다. 전체 도구의 조회 및 승인 거절 전후 파일 대조에서 판정 변경을 발견하지 못했습니다.
- 사진과 라인의 직접 합격, 운영 모델 지정, 자동 합격 예외 허용, 두 번째 확인 대기 중 설정 해제는 기존 시험에서 거절됐습니다. 일괄 이동, 이름표 가져오기, 사진 복원은 학습 자료 변경과 기존 검사 합격을 구분했습니다. AD-6과 AD-9는 별도 항목으로 남습니다.
- R170은 `approval_revision.py:98,206–220`에서 선택된 학습의 대기·진행 상태를 완료와 같게 비교합니다. 학습 직후 검사와 재평가, 설정 변경, 실패·중지·삭제와 모델 교체 대조에서 추가 합격 경로는 확인하지 못했습니다. 정규화 대상 도구 전체의 실행 중 변경 조합을 재현하지는 않았습니다.

백엔드 전체 시험, 웹 전체 시험, 실제 공급자와 운영 데이터, 라인 통신과 개별 작업 화면은 확인하지 않았습니다. 공개 실행은 하지 않았습니다. 새 사례의 승인과 재조회는 서버 시험으로 검증했습니다. 처음에 서버 기본 `python`을 찾지 못해 시험 시작 전에 종료됐고 프로젝트 지정 인터프리터로 실행했습니다. 직접 시작한 pytest, Vitest, Playwright와 빌드·미리 보기 프로세스는 종료됐습니다. 작업 폴더와 임시 폴더를 쓰는 잔여 프로세스와 미리 보기 수신 포트가 없음을 확인했습니다.
