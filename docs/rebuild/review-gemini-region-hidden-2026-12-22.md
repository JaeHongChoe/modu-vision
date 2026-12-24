# 가린 검사 영역의 자동 합격 금지 및 위치 확인 제거 독립 검토 (2026-12-22)
판정: **단독 병합 보류 (조건부 병합)** — 심각도 높음(High) 3건, 중간(Medium) 2건, 낮음(Low) 1건 (총 6건).
가린 곳이 있는 프로젝트에서도 확정 되돌리기(Undo)·지연 웹훅·라인 재전송·구형 이어받은 합격(`carriedDecision`) 경로로 자동 합격이 다시 살아나거나 외부에 전달될 수 있으므로, 아래 높음 3건을 차단하고 연동 브랜치와 결합한 뒤 병합해야 합니다.

검토 대상은 `JaeHongChoe/rc-regionalign-1` 브랜치(`cd0b0d198`, 기준 `JaeHongChoe/int-20261221...HEAD`, 49개 파일 +2,425 / -153줄; 위치 확인 2차 검토본 `4ac32143f...HEAD` 대비 제거분 72개 파일)입니다. 제품 코드는 수정하지 않고 정적 검토와 로컬 `mvl` 단일 시험 파일 실행으로만 확인했습니다.

---

## 처리 상태 (2026-12-23, 작성자 추가)

| 항목 | 상태 |
| --- | --- |
| 높음 1, 높음 2 | 판정 출구 브랜치를 합치며 닫음(2026-12-23). 같은 가림으로 판정한 예전 라인 합격의 재전송만 라인 브랜치를 기다림. [설계 기록](ft-regionalign-1-2026-12-22.md)의 "다른 작업과 합친 결과" |
| 높음 3 | 고침. `repeats_decision`, `recorded_digest`. 기준 맞춤의 같은 물음도 함께 고침 |
| 중간 1 | 이번 판에서 만들지 않음. 뒤의 판이 지킬 규칙을 설계 기록에 적음 |
| 중간 2 | 고침. 빠른 길이 같은 규칙을 거쳐 정식 길과 같은 수를 냄 |
| 낮음 1 | 고침. `predict.py`가 `inspection_region_hidden`으로 답함 |
| 항목 7의 2, 4 | 그대로 둠. 7의 3은 오기가 아니라 다른 브랜치의 열 제목(`pass_stops.HEADING`)임 |

## 1. 우선순위별 발견 사항

### [높음-1] 확정 판정 되돌리기(Undo)가 현재 가림 상태를 묻지 않고 이전의 ‘이어받은 합격’을 복원·웹훅 발송·라인 응답으로 되살림

- **심각도**: 높음 (High)
- **불량 부품 합격 유출 가능 여부**: **예** — 가린 곳이 있는 상태에서 불합격으로 덮어썼던 항목을 되돌리면 데이터베이스(`photos.decision="OK"`, `mes.decisions` `verdict="합격"`), 웹훅 발송 대기열(`mes.outbox`), 라인 `Idempotency-Key` 재전송 응답에 합격이 생성·전달됩니다. 나중의 영역 변경이 저장된 행을 합격으로 다시 쓰지 않는다는 불변식도 깨집니다.
- **근거**:
  - 검사 사진 되돌리기: `backend/api/v2/verdicts.py:210-213` (`elif base.get("source") and standing["returned"] is None: _base_photo(out, base, facts)`), `backend/api/v2/inspection.py:2249-2277`, `2300-2359` (`DELETE /inspections/{jid}/photos/{pid}/decision`, `carried.copy_reason` 호출), `backend/api/v2/carried.py:309-314`, `345-368` (`copy_reason` / `standing`은 원본 검사의 사람 확정 유지 여부만 보고 `inspection_region.hidden` / `outlived_pass`를 묻지 않음). 도우미 도구 `undo_inspection` 및 `backend/assistant/decision_preview.py:250-262`도 같은 경로를 탑니다.
  - 라인 판정 되돌리기: `backend/api/v2/verdicts.py:368-371` (`if base["verdict"] == "합격" and carried and not marked:`), `backend/api/v2/carried.py:434-477` (`derive_line` / `store_line`), `backend/api/v2/line_inference.py:867-881` (`after_undo`), `884-942` (`PUT /line-decisions/{decision_id}/confirmation`, `verdict=None`). 도우미 도구 `confirm_line`도 같은 경로를 탑니다.
  - `verdicts` 규칙 4(`backend/api/v2/verdicts.py:214`, `376`)는 모델 자체의 자동 합격 복귀만 막고 `base.get("source")` / `carried`는 예외로 통과시킵니다.
- **재현 절차**:
  1. 가림이 없는 영역(예: `exclude=[KEEP]`, 판 1)에서 검사 1의 사진 A를 사람이 `합격(OK)`으로 확정합니다.
  2. 같은 영역(판 1)에서 검사 2(또는 분류·이상 탐지 라인 요청; `fieldAssignment` 포함 시 사진 미보관 상태에서도 `confirmation_basis == "part"`로 편집 가능)에 같은 바이트의 사진 A를 넣어 이어받은 합격(`decision="OK", sourceRun=검사1` / 라인 `verdict="합격", carriedDecision={...}`)을 만듭니다.
  3. 검사 영역에 가린 곳(`handling="mask"`, 판 2)을 저장합니다. (또는 이전 버전에서 가린 영역 아래 기록된 이어받은 합격을 업그레이드합니다.)
  4. 작업자가 검사 2의 사진 A를 `override=True`로 `NG`(불합격) 확정하거나, 라인 기록을 `verdict="NG"`로 덮어씁니다(`keep_base()` / `keep_line_base()`가 최초 이어받은 합격을 `base`로 고정).
  5. 가린 영역(판 2)이 유지된 상태에서 해당 사진에 `DELETE .../decision`(또는 라인 `PUT .../confirmation` `{"verdict": null}`)으로 되돌리기를 호출합니다.
  6. 즉시 `OK` / `합격`으로 복원되고 `decision_records.save`(`backend/api/v2/carried.py:475`, `backend/api/v2/inspection.py:2352`)가 `mes.outbox`에 `"verdict": "합격"` 알림을 새로 적재하며 라인 `mes.line_requests` 캐시도 `"합격"`으로 되돌아갑니다. 검사 사진의 판정별 복사 폴더 복사는 `sorted_copy`가 `outlived_pass`로 막지만, 웹훅 발송·HTTP 응답·운영 추이 합격 수·라인 재전송은 막히지 않습니다.

### [높음-2] 현 브랜치(`cd0b0d198`) 단독 상태에서 지연 웹훅 발송(`_deliver_one`)과 라인 `Idempotency-Key` 재전송(`infer`/`current_answer`)이 가림·영역 변경 뒤에도 `"합격"`을 그대로 외부에 전달함

- **심각도**: 높음 (High — 단독 병합 차단 조건)
- **불량 부품 합격 유출 가능 여부**: **예** — 영역 변경·가림 추가 전에 적재된 미발송 웹훅이나 같은 `Idempotency-Key`의 라인 재요청이 가린 영역 활성화 뒤에도 외부 MES/PLC에 `"합격"`을 내보냅니다.
- **근거**:
  - 지연 웹훅: `backend/api/v2/decision_records.py:1132-1190` (`_deliver_one`은 `OPERATIONAL_ALERTS`만 정제하고 판정 알림 `body`는 `inspection_region.outlived_record` 확인 없이 그대로 서명·전송함). `HEAD` 기준으로 `inspection_region.outlived_record`(`backend/api/v2/inspection_region.py:292-302`)를 호출하는 제품 코드(`backend/api/`)는 0곳입니다.
  - 라인 재전송: `backend/api/v2/line_inference.py:322-377` (`current_answer`) 및 `573-612` (`infer`). `set_inspection_region`(`backend/api/v2/inspection_region.py:944`)은 `store.invalidate_pass_exceptions(..., changed_rule=False)`를 호출해 `passRuleRevision`을 올리지 않으며, `infer`의 재전송 분기는 `normalRevision`, `passRuleRevision`, `reentry_at`, `drift_watch.overlaps`, `carried` 철회만 확인하고 `inspection_region.hidden(state)`나 `outlived_record`를 확인하지 않습니다(`backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py:167-184`에 `@defect` `xfail`로 기록됨).
  - 저자 보고서(`docs/rebuild/ft-regionalign-1-2026-12-22.md:61-75`)도 두 지점을 각각 `pass_stops` 브랜치와 라인 재전송 브랜치 병합 시 연결할 항목으로 남겨 두었으므로, 두 호출부가 연결되어 검증되기 전에는 본 브랜치만 단독 병합·배포할 수 없습니다.
- **재현 절차**:
  1. (웹훅) 수신기가 일시 중단된 상태에서 가림 없는 영역으로 자동 합격을 발생시켜 `mes.outbox`에 적재한 뒤, 가린 영역(`handling="mask"`)을 저장하고 수신기를 복구해 `_deliver_one`을 실행하면 `"verdict": "합격"` 페이로드가 그대로 전송됩니다.
  2. (라인 재전송) 가림 없는 영역에서 `Idempotency-Key: k1`으로 `POST /models/{mid}/infer`를 호출해 `"합격"`을 받은 뒤, 가린 영역을 저장하고 같은 바이트와 `Idempotency-Key: k1`으로 다시 요청하면 `"합격"`이 그대로 반환됩니다.

### [높음-3] `inspection_region.outlived_record`의 구형 이어받은 합격(`carriedDecision`) 누락 및 빈 `policy` 사전(`{}`) 판별 오류

- **심각도**: 높음 (High — `pass_stops` 연결 뒤에도 구형·정책 누락 원장 합격을 통과시킴)
- **불량 부품 합격 유출 가능 여부**: **예** — 향후 `pass_stops`에서 지연 웹훅이나 목록·재전송이 `outlived_record`를 호출하더라도, 이전 버전에서 기록된 이어받은 합격이나 `policy={}`로 저장된 합격이 가림·설정 읽기 실패·영역 변경 상태에서 `None`(유효한 현재 합격)으로 오판됩니다.
- **근거**:
  - **결함 3-A (`carriedDecision` 미확인)**: `backend/api/v2/inspection_region.py:299-301`은 `photo = dict(verdict="OK", decision="OK" if row.get("humanVerdict") else None, ...)`와 `dict(sourceRun=row.get("decisionSourceRun"))`만 넘기고 `row.get("carriedDecision")`을 확인하지 않습니다. 반면 구형 원장 기록은 이어받은 합격을 `humanVerdict="OK"`, `carriedDecision={"sourceRun": ...}`, `decisionSourceRun=None` 형태로 저장합니다(`backend/api/v2/field_evidence.py:129-131`, `backend/api/v2/calibration.py:59-61`, `backend/api/v2/decision_records.py:567, 643, 719`가 이를 명시적으로 처리). 그 결과 `outlived_pass`(`backend/api/v2/inspection_region.py:287-288`)가 사람이 직접 확정한 합격으로 오인해 `hidden(state) == True`이거나 `state is None`(설정 읽기 실패)일 때조차 `None`을 반환합니다. 같은 이유로 `297`줄의 `(not row.get("humanVerdict") or row.get("decisionSourceRun"))` 조건도 `carriedDecision`을 놓칩니다.
  - **결함 3-B (`not isinstance(policy, dict)`의 빈 사전 `{}` 누락)**: `backend/api/v2/decision_records.py:317`, `331`(`derive`)은 `facts = spec.get("policy") or {}`로 저장하므로, 정책이 없거나 읽지 못한 검사 기록은 `row["policy"]`가 `None`이 아니라 빈 사전 `{}`입니다. `outlived_record`(`backend/api/v2/inspection_region.py:297`)는 `if not isinstance(policy, dict)`로 검사하므로 `policy == {}`에서 `False`가 됩니다. 이후 `scored_digest(photo)`(`247`줄)가 기본값 `WHOLE_PHOTO`를 반환하므로, 과거에 검사 영역을 썼다가(`state["inspectionRegionHistory"]` 존재) 현재 사진 전체(`WHOLE_PHOTO`, 가림 없음)로 되돌린 프로젝트에서는 어떤 영역에서 판정되었는지 알 수 없는 기록에 대해 `UNREADABLE_REASON` 대신 `None`을 반환합니다.
- **재현 절차**:
  1. (3-A) `row = {"verdict": "합격", "humanVerdict": "OK", "carriedDecision": {"sourceRun": "run_old"}, "policy": {}}`에 대해 가린 영역 상태 `state = {"inspectionRegion": {"revision": 2, "include": [], "exclude": [COVER], "outside": "review"}}` 또는 `state = None`으로 `inspection_region.outlived_record(row, state)`를 호출하면 `inspection_region_hidden` / `inspection_region_unreadable` 대신 `None`이 반환됩니다.
  2. (3-B) `row = {"verdict": "합격", "policy": {}}`와 `state = {"inspectionRegionHistory": [{"revision": 1}]}`로 `inspection_region.outlived_record(row, state)`를 호출하면 `policy=None`일 때(`UNREADABLE_REASON`)와 달리 `None`이 반환됩니다.

### [중간-1] 분류·이상 탐지 프로젝트에서 `field_evidence`가 가린 영역을 모른 채 현장 자동 합격 게이트(`verifiedOpened=1`)를 열고 `audit_sample` 및 권한 보류 사유로 고정 사유(`inspection_region_hidden`)와 화면 집계를 왜곡함

- **심각도**: 중간 (Medium — 단일 고정 사유 규칙, `heldGoodReviewCount`, 결과·운영 화면의 현장 검증 개방 수치 및 표본 확인 기한 경고 오염)
- **불량 부품 합격 유출 가능 여부**: **아니오** — `backend/api/v2/inspection.py:793`, `825` 및 `backend/api/v2/line_inference.py:478`이 `verdict == "OK"` / `"합격"`을 최종적으로 `"REVIEW"` / `"재검"`으로 막으므로 자동 합격은 나가지 않습니다.
- **근거**:
  - `backend/api/v2/field_evidence.py:194-210` (`current_controls`), `310-338` (`permission`), `510-600` (`assign`, `route`)에 `inspection_region.hidden(state)` 확인이 없습니다.
  - `backend/api/v2/inspection.py:757-783`, `821-830`과 `backend/api/v2/line_inference.py:403-426`, `477-484`에서 `field_evidence.route`가 먼저 실행된 뒤, 사후 가림 덮어쓰기는 `verdict == "OK"` / `"합격"`이거나 `reason`이 `("pass_candidate_held", "inspection_region_changed")`일 때만 `inspection_region_hidden`으로 바꿉니다.
  - 따라서 분류·이상 탐지 프로젝트에서 가린 영역을 둔 채 저장 평가 기준 충족 + 현장 불량 부품 약 60개 무결점 확인이 쌓이면:
    1. `permission`이 `verified=True, reviewAllNormal=False`를 반환해 `mes.field_units`에 `verifiedOpened=1`을 기록하고, 합격 후보의 5%(또는 `secondCheckPercent`)를 `stream="audit"`, `reason="audit_sample"`, `heldModelGood=False`, 24시간 `auditDeadline`으로 배정합니다.
    2. 이 5% 사진들과 `inherited_review`, `overdue_audit`, `confirmed_pass_miss`, `unmeasured_pass_miss`, `unverifiable_inputs`, `redesignation_confirmation_required` 해당 사진들은 `inspection_region_hidden`으로 바뀌지 않습니다.
    3. 폴더·실시간 검사에서 `audit_sample` 사진은 `heldModelGood=False`가 되어 `backend/api/v2/inspection.py:1487`, `1566`(`heldGoodReviewCount`)에서 누락되고, `backend/api/v2/report_tables.py:669`(`blind_sample`)에 의해 CSV·보고서에서 모델 예측이 가려지며, 24시간 뒤 미확인 시 `overdue_audit` 운영 알림이 발생합니다.
    4. 결과 확인 화면(`web/src/screens/result/PassEvidence.tsx:373-391`)에 현장 검증으로 열린 모델 수와 표본 확인 수가, 운영 현황 화면(`web/src/screens/operation/OperationOverview.tsx:935-942`, `1185-1193`)에 표본 확인 기한 대기가 노출되어 "가린 곳이 있으면 자동 합격이 없다"는 안내와 어긋납니다. `backend/tests/test_region_hidden.py:77`의 `operating` 픽스처가 `fieldConfig=None`인 `detection`만 사용해 시험에서 잡히지 않았습니다.
- **재현 절차**:
  1. 양품/불량 분류(`classification`) 프로젝트에 가린 영역(`exclude=[COVER]`)을 설정하고, 저장 평가 기준(시험 불량 30장 이상, 놓친 불량 0장)을 충족한 모델을 운영 모델로 지정합니다.
  2. 폴더 또는 라인 검사로 불량 부품 60개를 넣어 사람이 모두 불합격으로 확정합니다.
  3. 이후 양품 사진 100장을 폴더 검사로 실행하면 약 95장은 `reason="inspection_region_hidden"`, 약 5장은 `reason="audit_sample"`(`heldModelGood=False`, `auditDeadline` 설정)로 기록되고 `mes.field_units.verifiedOpened`가 `1`이 됩니다.

### [중간-2] 후보 탐색(`search_jobs`) 및 검증 분할 비교의 빠른 경로 `training_options.validation_metrics`가 분할·이상 탐지에서 가린 영역을 무시하고 재검 수와 놓친 불량 수를 잘못 집계함

- **심각도**: 중간 (Medium — 후보 모델 순위 왜곡 및 검증 `missed`/`review` 수치 오집계)
- **불량 부품 합격 유출 가능 여부**: **아니오** — 후보 탐색 순위와 `split="val"` 비교 지표에만 영향을 주며 실제 검사 판정 경로는 `routes._predict`를 거칩니다.
- **근거**:
  - `backend/api/v2/training_options.py:912-915`: `if ranking_candidates and (root / "validation-only.json").is_file() and inspection_region.same_as_training(project, model, state): entries.append(validation_metrics(project, model, root, state)); continue`.
  - 분류 빠른 경로(`backend/api/v2/training_options.py:934`)에는 `or inspection_region.hidden(state)`가 추가되었으나 `validation_metrics`(`1213-1244`)에는 가린 영역 처리가 빠졌습니다.
  - **불량 영역 분할(`segmentation`)**: `segmentation_runtime.assessment`(`backend/engine/segmentation_runtime.py:88-149`)는 `inspection_region.hidden(state)`를 확인하지 않으므로(또한 `segmentation_runtime.evaluate`는 `"review"` 영역 밖 불량 후보를 `REVIEW`로 바꾸는 `region_geometry.apply`도 적용하지 않음) 가린 영역에서 학습된 후보 모델의 합격 후보가 `v == "OK"`로 남아 `review = 0`, `flaggedGood = 0`으로 집계됩니다. 후보 A 학습 뒤 영역을 가리고 후보 B를 학습한 탐색에서는 후보 A가 정식 경로(`review = 양품 수`)로, 후보 B가 `validation_metrics`(`review = 0`)로 채점되어 `search_jobs.rank`(`backend/api/v2/search_jobs.py:304`, `metrics["review"] + rejects`)가 후보 B를 부당하게 우선할 수 있습니다.
  - **이상 영역 찾기(`anomaly`)**: `validation-only.json`에는 `test` 분할 행이 없어 `anomaly.assessment`가 `reason = "no_independent_defect_check"`(보류)를 반환하고 `anomaly.decision`이 `fail_cut` 미만의 모든 사진에 `"REVIEW"`를 반환합니다. 그런데 `validation_metrics`(`backend/api/v2/training_options.py:1236`)는 `missed=sum(ng and v == "OK" for ng, v in pairs)`로 세기 때문에, 점수가 `pass_cut` 미만인 실제 놓친 불량까지 **`missed = 0`으로 집계됩니다**(정식 경로 `_score` `1018`줄은 `pass_candidate` / `model_verdict == "OK"`로 집계).
- **재현 절차**:
  1. 분할(`segmentation`) 프로젝트에서 가린 영역(`exclude=[COVER]`)을 저장한 뒤 2개 이상의 후보로 후보 탐색(`search_jobs`)을 실행해 `validation-only.json`을 생성합니다.
  2. `training_options.compare(None, project, candidate_ids, split="val", search_policy)`를 호출하면 가린 영역임에도 `review`가 `0`으로 반환됩니다(이상 탐지에서는 `score < passThreshold`인 검증 불량이 있어도 `missed == 0`으로 반환).

### [낮음-1] 내보낸 모델 패키지의 예시 실행기(`package_example.py` → `predict.py`)가 `has_mask(region)` 및 `inspection_region_hidden` 사유를 구현하지 않음

- **심각도**: 낮음 (Low — 기본 내보내기 설정 `suspendOK: true`가 합격을 막고 있어 기본 상태에서는 유출 없음)
- **불량 부품 합격 유출 가능 여부**: **기본 패키지에서는 아니오** (`backend/api/v2/packages.py:212`가 모든 패키지에 `policy["suspendOK"] = True`를 고정). 단, 사용자가 현지 시험 등을 위해 `metadata.json`의 `"suspendOK"`를 `false`로 수정하면(`backend/tests/test_acceleration.py:810` 사례) 가린 영역이 있어도 `"verdict": "OK"`가 출력됩니다.
- **근거**:
  - `backend/api/v2/package_example.py:50-81`, `139-224`, `324-331`: `masked_bytes`로 회색 마스킹을 적용하고 `region_geometry.apply`(영역 밖 `NG` → `REVIEW`)만 호출할 뿐, `region_geometry.has_mask(region)`일 때 합격을 막거나 `reason="inspection_region_hidden"`을 기록하는 코드가 없습니다.
  - 그 결과 가린 영역 패키지의 `predict.py` 출력은 합격 후보에 대해 `"verdict": "REVIEW"`만 내고 `"reason": "inspection_region_hidden"`을 담지 않으며(패치 모델은 `"reason": "automatic_pass_suspended"`), `packages.readme`(`backend/api/v2/packages.py:326`)의 설명과 달리 `suspendOK` 플래그 하나에만 의존합니다. `predict.py --check openvino`(`package_example.py:239-280`)에는 서버 `acceleration.py:583`의 `before_hold` 대응 처리가 없으나 수치 점수 허용치(`TOLERANCE = 0.001`, `scoreShiftExceeded`)가 함께 검사되므로 느슨해진 가속 모델이 통과되지는 않습니다.
- **재현 절차**:
  1. 가린 영역이 있는 분류 또는 검출 프로젝트에서 모델 패키지를 내려받아 `predict.py`로 양품 사진을 실행하면 `"verdict": "REVIEW"`에 `"reason": "inspection_region_hidden"`이 없습니다.
  2. 압축을 푼 `metadata.json`에서 `"suspendOK": false`로 바꾼 뒤 `predict.py`를 실행하면 `inspectionRegion`에 `"handling": "mask"`가 들어 있음에도 `"verdict": "OK"`가 출력됩니다.

---

## 2. 항목별 상세 검증 결과 (이상 없음을 확인한 경로 포함)

### 항목 1. 자동 합격을 낼 수 있는 모든 경로(14개)와 5가지 사건 순서

| 경로 | 가린 영역 확인 위치 | 결과·비고 |
| --- | --- | --- |
| 1. 단일 사진 판정 (`POST /models/{mid}/predict`) | `routes.py:3619-3645` (`_predict`: `prepare` + `finish`), 응답 직전 `inspection_region.recheck`(`inspection_region.py:305-310`) | 이상 없음 |
| 2. 사진 등록·업로드·서버 폴더 검사 | `inspection.py:1872-1940` (`freeze_policy`), `work` 루프 `inspection.py:725, 745, 820-830, 842` | 이상 없음 (단, 분류·이상 탐지 `field_evidence` 사유·표본은 **[중간-1]**) |
| 3. 실시간 감시 폴더 | `inspection.py:1943-2010`, `work` 루프 `725, 745, 820-830`, `copy_watch_results`(`934-975`, `live(project)`) | 이상 없음 |
| 4. 라인 판정 (`POST /models/{mid}/infer`) | `line_inference.py:284-296` (`evaluate`), `380-520` (`record_line`, `project_lock` 하 `state` 재조회 및 `475-484` `region_hidden`) | 신규 판정은 이상 없음. `Idempotency-Key` 재전송(`322-377`, `587-612`)은 **[높음-2]** |
| 5. 다시 평가 (`POST /models/{mid}/evaluations`) | `training_options.py:1402-1455`, `routes.py:2934-2960` (`_predict`), `inspection_region.pass_context`(`527-552`), `check_approval`(`567-579`) | 이상 없음 (`model_verdict`로 놓친 불량 유지, 예외 허용 HTTP 409 거부) |
| 6. 모델 비교 (`POST /models/compare`) | `training_options.py:864-1065` (`875-877` `live(project)` 1회 고정·실패 시 503, 분류 빠른 경로 `934`, 정식 경로 `979`) | 일반 비교는 이상 없음. `ranking_candidates` 검증 빠른 경로는 **[중간-2]** |
| 7. 후보 탐색 (`search_jobs` / `automatic_training`) | `search_jobs.py:163, 390, 505` (시작 시 영역 스냅샷 고정); `automatic_training.py:55-90`은 단일 학습만 시작 | 분할·이상 탐지 `validation_metrics` 빠른 경로는 **[중간-2]** |
| 8. 첫날 기준 맞춤 및 미리보기 | `calibration.py:282-320` (`collect_rows` digest 일치만 수집), `498-525` (`force_hold = True`), `routing_forecast.py:273-276, 314-322` | 이상 없음 (`apply_calibration`은 기준선을 올리기만 함) |
| 9. 모델 패키지·가속 비교 | `packages.py:212` (`suspendOK = True`), `inspection_region.py:555-564`, `packages.py:324-327`, `acceleration.py:583` (`before_hold`) | 기본 패키지는 이상 없음. `predict.py` 방어 심층성은 **[낮음-1]** |
| 10. 사람의 앞선 확정 판정 이어받기 | `inspection.py:820-830` (`prior = decided = None`), `line_inference.py:475-484` (`carriedDecision=None`), `inspection_evidence.py:57-61` | 신규 이어받기는 이상 없음 (가림 해제 뒤에도 다른 판의 확정은 이어받지 않음) |
| 11. 확정 되돌리기 (Undo) | `verdicts.py:210-213, 368-371`, `inspection.py:2249-2359`, `carried.py:309-368, 434-477`, `line_inference.py:867-942` | 모델 자체 합격 복귀는 차단하나 이어받은 합격 복귀는 미차단 → **[높음-1]** |
| 12. 나중의 판정별 복사·지연 실시간 복사 | `sorted_copy`(`inspection.py:1049-1114`, `outlived_pass` + `same(before, after)` 409), `copy_watch_results`(`944-975`), `live_copies.take_back`(`live_copies.py:293-358`) | 이상 없음 |
| 13. 나중에 보내는 알림 (웹훅·메일) | `alert_mail.py`(운영 경고 전용, 판정별 합격 메일 없음), `decision_records._deliver_one`(`decision_records.py:1132-1190`) | 웹훅 미연결 → **[높음-2]**, 연결 후 `outlived_record` 결함 → **[높음-3]** |
| 14. 도우미 도구 (`backend/assistant/`) | `route_policy.py:1-140`, `runtime.py:520-645` (`region={"revision", "masked", "whole"}` 요약만 노출) | 우회 경로 없음. `undo_inspection`/`confirm_line` 및 `decision_preview.py:250-262`는 **[높음-1]** 영향 |

5가지 사건 순서 점검 결과:
1. **배치 실행 도중 가림 활성화**: 단일 사진(`recheck`), 폴더·업로드·실시간(`work` 내 사진별 `store.metadata` 재조회, `sorted_copy`의 `same(before, after)` 409, `copy_watch_results`의 `live`), 라인(`record_line` 내 `project_lock` 하 `state` 재조회) 모두 사진 단위로 즉시 잡습니다.
2. **설정을 읽을 수 없음**: `routes._predict`(`3622-3625`), `recheck`(`305-310`), `outlived`(`268-269`), `sorted_copy`, `csv_chunks`, `compare` 모두 `inspection_region_unreadable` 재검 또는 503으로 안전하게 실패합니다. 단, `outlived_record`의 `policy == {}` 및 `carriedDecision` 예외는 **[높음-3]**을 보십시오.
3. **규칙 도입 전에 저장된 결과**: `inspectionRegion` 스탬프가 없으면 `scored_digest`가 `WHOLE_PHOTO`로 읽으므로 현재 가린 곳이 있으면 `HIDDEN_REASON`, 가리지 않은 영역이 있으면 `CHANGED_REASON`으로 판정별 복사를 막습니다. 지연 웹훅·라인 재전송·되돌리기는 **[높음-1, 2, 3]**에 해당합니다.
4. **이전 버전에서 업그레이드된 프로젝트**: 저장된 `position` / `positionCheck` / `autoOkOverride`가 있어도 새 판정에서는 `hidden(state)`가 항상 우선해 자동 합격을 막습니다(`backend/tests/test_region_hidden.py:251-261`). 업그레이드 전 기록된 이어받은 합격에 대한 되돌리기(**[높음-1]**)와 `outlived_record`(**[높음-3]**)는 보완이 필요합니다.
5. **규칙 도입 전에 내보내 나중에 실행하는 모델 패키지**: 이전 버전에서도 `backend/api/v2/packages.py:212`가 `policy["suspendOK"] = True`로 내보냈으므로 수정하지 않은 패키지는 `"OK"`를 출력하지 않습니다(**[낮음-1]** 참조).

### 항목 2. "가림(hidden)"의 정의와 경계 사례

- **처리(`handling`) 값 전수**: 초기 도입 커밋(`a8a162985`)부터 현재까지 `HANDLING = ("review", "mask")` 두 값뿐입니다(`backend/api/v2/region_geometry.py:25`). 생략 시 기본값은 `"review"`(`60`, `74`줄). 알 수 없는 문자열·타입·손상된 JSON이 저장되어 있으면 `canonical()`이 `ValueError`/`TypeError`를 던지고 `READ_ERRORS`(`backend/api/v2/inspection_region.py:72`)에 잡혀 `inspection_region_unreadable` 재검으로 처리되므로 "가린 곳 없음"으로 잘못 읽히지 않습니다.
- **`include`가 비어 있을 때 `outside="mask"`**: `canonical()`(`backend/api/v2/region_geometry.py:76`)이 사진 전체가 검사 영역 내부이므로 외부 자체가 없어 `outside="review"`, `outsideReason=""`로 정규화합니다. `include`가 하나라도 있고 `outside == "mask"`이거나, `exclude` 중 하나라도 `handling == "mask"`이면 `has_mask`(`88-91`줄)가 `True`를 반환합니다.
- **크기가 0인 영역**: 사각형(`kind="rect"`)은 소수 여섯째 자리 반올림 뒤 `x0 == x1` 또는 `y0 == y1`이면 `ValueError` → HTTP 422 `invalid_region`으로 거부됩니다(`region_geometry.py:48-49`). 웹 편집기(`web/src/domain/region.ts:104`, `MIN_SIDE = 0.005`)도 0.5% 미만 드래그를 거부합니다. 다각형(`kind="polygon"`)은 꼭짓점 3개 이상만 검사해 넓이 0인 공선 세 점도 API로 저장되지만(`50-52`줄), `handling="mask"`이면 픽셀이 가려지지 않아도 `has_mask`가 `True`가 되어 보수적(자동 합격 금지)으로 작동합니다.
- **사진 밖 좌표**: `_coord`(`region_geometry.py:31-35`)가 `bool`, 비유한 실수(`NaN`/`Inf`), `0` 미만, `1` 초과를 모두 `ValueError` → HTTP 422로 거부합니다.
- **가렸다가 다시 해제한 영역**: 가린 동안 쌓인 `REVIEW` 결과는 데이터베이스에 그대로 남고 합격으로 돌아가지 않습니다. 가린 동안 사람이 직접 확정한 합격은 당시 영역 `digest`가 `inspection_evidence.fingerprint`(`backend/api/v2/inspection_evidence.py:57-61`)에 포함되어 해제 뒤 새 판에서는 이어받지 않습니다. 가림을 저장할 때 `store.invalidate_pass_exceptions`(`backend/api/v2/inspection_region.py:944`)가 `autoOkOverride`를 삭제하므로 이전 담당자 예외도 되살아나지 않습니다.

### 항목 3. 위치 확인 제거 완전성 및 이전 설정 잔존 프로젝트 동등성

- 저장소 전체 검색으로 제거 대상 5개 설정(`positionAnchor`, `anchorOnPart`, `positionTolerance`, `positionCheck`, 검사 영역용 `referencePhotoId` — 남은 `referencePhotoId`는 문자 읽기 OCR `text_reading` 기능), 3개 주소(`/inspection-region/reference.png`, `/photos/{photo_id}/region-position`, `/inspection-region/unplaced`), 1개 화면 카드(`RegionPosition.tsx` / `AnchorMissing.tsx`), 2개 사유 코드(`region_misaligned`, `region_unconfirmed`), 계산·측정 모듈(`region_position.py`, `measure_region_position.py`)이 백엔드, 웹, 생성 타입(`web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts`), 설명서(`docs/manual/`), 도우미(`backend/assistant/`) 어디에도 남아 있지 않음을 확인했습니다. 남은 언급은 연구·검토 기록(`docs/rebuild/*regionalign*`)과 잔존 설정 무시 회귀 시험(`backend/tests/test_region_hidden.py:251-261`)뿐입니다.
- **잔존 설정 프로젝트 동등성**: `region_geometry.canonical`(`region_geometry.py:66-85`)이 허용된 키(`include`, `exclude`, `outside`, `outsideReason`)만 읽고 FastAPI 응답 모델이 여분 키를 버리므로, 판정·보류·API 응답은 해당 설정이 없던 프로젝트와 동일합니다(다음 저장 시 덮어써짐). 다만 미병합 개발 빌드(`a2e933da4..4ac32143f`)를 돌렸던 프로젝트에서만 (1) `v2/region-references/*.png` 파일이 디스크에 남고(읽는 코드 없음), (2) 그 빌드가 원장에 남긴 `region_unconfirmed`/`region_misaligned` 사유는 일반 문구(`"서버가 알려 준 이유 코드입니다."`)로 표시되며 `operation_trends.py` / `field_learning.py`가 `positionCheck.modelVerdict` 보조 필드를 읽지 않습니다.

### 항목 4. 저장된 결과와 영역 판 요약값(`digest`) 및 무변경 원칙

- **모델이 보는 것이 달라지는데 `digest`가 그대로인 변경**: **없음**(SHA-256 충돌 제외). `has_mask`, `raster`, `masked_bytes`, `apply`가 참조하는 모든 값은 `canonical(region)`의 출력뿐이며, `digest`(`region_geometry.py:94-97`)는 바로 그 `canonical(region)`의 정렬된 JSON SHA-256 해시입니다.
- **모델이 보는 것은 같은데 `digest`가 바뀌는 변경 (역방향, 모두 보수적 방향)**:
  1. `handling="review"` 도형만 추가·이동·삭제한 경우(`masked_bytes`는 원본 그대로, 후처리만 변경 — 의도된 설계).
  2. 픽셀 마스크(`raster`)와 후처리 결과까지 완전히 같은 기하학적 동치 표현: ① `include`/`exclude` 도형 순서 변경, ② 같은 사각형을 `kind="rect"`(2점) 대신 `kind="polygon"`(4점)으로 그리거나 꼭짓점 시작점·회전 방향 변경 또는 변 위 공선 점 추가, ③ 완전히 겹치는 중복 도형 추가, ④ `[[0, 0], [1, 1]]` 전체 포함 사각형(특히 `outside="mask"`면 회색 픽셀 0개인데도 `has_mask=True`로 자동 합격 금지), ⑤ 1픽셀 미만 미세 좌표 이동(`0.000001`), ⑥ `-0.0`과 `0.0`(`round(-0.0, 6)`이 `"-0.0"`으로 직렬화).
- **나중의 영역 변경이 저장된 행을 고치지 않는다는 주장**: `set_inspection_region`(`inspection_region.py:875-960`), `sorted_copy`(`inspection.py:1049-1114`), `csv_chunks`(`inspection.py:1145-1235`), `make_inspection`(`report_tables.py:675-735`) 모두 `photos`나 `mes.decisions` 행을 `UPDATE`하지 않음을 확인했습니다. 다만 ① 설정 읽기 실패(`live(project) is None`) 시에는 DB 행을 고치지 않되 CSV(`inspection.py:1187-1190`)와 검사 보고서(`report_tables.py:689-692`) 출력 행이 `현재 판정 = 재검`으로 바뀌며(의도된 동작), ② 실시간 복사가 이미 합격 폴더에 넣은 파일은 사람이 판정을 뒤집을 때만 `live_copies.take_back`이 회수합니다(영역 변경만으로는 지우지 않음). ③ Undo 시 행이 `OK`/`합격`으로 다시 써지는 예외는 **[높음-1]**, 지연 웹훅·라인 재전송 미차단은 **[높음-2]**입니다.

### 항목 5. 화면과 보고서의 숫자 및 한국어 문구

- **숫자 집계**: `operation_trends.py:30-31`과 `report_cover.py:21-31`의 `HELD_REASONS`에 `"inspection_region_hidden"`이 포함되어 모델 실패·불확실한 사진·오판정으로 잘못 집계되지 않습니다. 검사 보고서(`report_tables.py:694-730`, `report_cover.py:648-671`)와 CSV(`inspection.py:1192-1228`)도 과거 자동 합격의 `현재 판정`과 `현재 재검` 수를 유지하고 `지금은 합격으로 내보내지 않는 이유` 열과 `현재 검사 영역` 행에 사유를 병기합니다. 분류·이상 탐지에서 `audit_sample`이 섞이며 `heldGoodReviewCount`와 표본 확인·개방 수치가 어긋나는 문제는 **[중간-1]**을 보십시오.
- **모델이 합격시켰을 불량을 여전히 모델의 놓친 불량(미검)으로 세는지**: 재평가·비교 정식 경로(`training_options.py:667-679` `model_verdict`, `1018` `pass_candidate`), 분류 빠른 경로(`938-939`), 현장 학습·추이(`field_learning.py:72`, `operation_trends.py:110` `wouldPass`), 현장 근거(`field_evidence.py:265` `would_pass`), 첫날 기준 맞춤(`calibration.py:515` `defectPassCandidates`) 모두 보류 전 모델 판단 기준으로 놓친 불량에 포함합니다. 유일한 예외는 이상 탐지 후보 탐색의 `validation_metrics` 빠른 경로(`training_options.py:1236`)입니다(**[중간-2]**).
- **한국어 문구**: `web/src/messages.region.ts:16-17, 24-25, 70, 144, 221-222, 254-258`, `web/src/messages.inspect.ts:186-187`, `docs/manual/quality.md:422, 430`, `docs/manual/glossary.md:33` 모두 용어집에 맞는 격식체(`합니다체`)로 "자동 합격을 쓰려면 검사 영역에서 가림을 해제하십시오" / "`재검으로 보냄`으로 바꾸십시오"를 평이하고 분명하게 안내합니다. 편집 화면(`web/src/screens/data/RegionSetup.tsx:969-973`)의 라디오 버튼 바로 아래에는 `hiddenNoPassTitle` + `hiddenNoPass`만 보이나, 옆 상태 상자(`ModelStatus`)와 저장 후 화면들이 해제 방법을 명시합니다.

### 항목 6. 시험 대조 및 4개 예상 실패(`xfail`) 검증

로컬 Mac에서 `mvl`로 `python -m pytest backend/tests/test_region_hidden.py -rxX`를 실행한 결과 **90 passed, 4 xfailed, 0 failed, 0 skipped (13.51s)**였습니다.

4개 `xfail` 노드 ID (모두 `strict=True, raises=AssertionError`):
- `backend/tests/test_region_hidden.py::test_a_list_names_the_stop_beside_an_outlived_pass[list]`
- `backend/tests/test_region_hidden.py::test_a_list_names_the_stop_beside_an_outlived_pass[export]`
- `backend/tests/test_region_hidden.py::test_a_list_names_the_stop_beside_an_outlived_pass[search]`
- `backend/tests/test_region_hidden.py::test_a_list_names_the_stop_beside_an_outlived_pass[photos]`

4건 모두 픽스처와 HTTP 200 조회(`GET /decisions`, `GET /decisions?format=jsonl`, `GET /decision-search?verdict=합격`, `GET /inspections/{jid}/photos`)가 정상 수행된 뒤 `assert CHANGED in json.dumps(listed(...))`에서만 `AssertionError`로 실패합니다. 주석에 적힌 이유(`decision_records.show_verdict`를 소유한 브랜치에서 별도 필드를 붙여 `outlived_record`/`outlived_pass`를 채우기 전)와 실제 실패 원인이 정확히 일치합니다(`backend/api/v2/decision_records.py:553-574, 617-662, 706-745`, `backend/api/v2/inspection.py:1656-1725`). 별도로 `backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py:146, 167, 282`에 라인 재전송 브랜치 몫의 `@defect`(`strict=True, raises=Violation`) `xfail` 3건이 남아 있습니다.

| 구분 | 속성 |
| --- | --- |
| 시험 있음 | 5개 기본 경로(`single`, `upload`, `folder`, `watch`, `line`) 가림 차단 및 모델 실행 중 영역 변경 경합, 설정 읽기 실패(`routes._predict`, `recheck`, `sorted_copy`, `csv_chunks`, `compare`), 이어받은 합격 차단 및 가림 해제 후 미복귀, 잔존 위치 확인 설정/`autoOkOverride` 무시, 판정별 복사(`sorted_copy`, 지연 `copy_watch_results`)와 CSV·검사 보고서의 과거 합격 보존 및 중단 사유 열, 모델 비교·후보 탐색(`detection`) 영역 고정, `acceleration.compare`, 도우미 요약 프라이버시, 웹 컴포넌트(`web/src/screens/data/RegionHidden.test.tsx`) |
| 시험 없음 | ① 이어받은 합격을 불합격으로 덮어쓴 뒤 되돌리기(Undo) — 사진·라인·도우미(**[높음-1]**), ② 지연 웹훅 `_deliver_one`의 영역 변경·가림 후 발송 차단(**[높음-2]**), ③ `outlived_record`에 구형 `carriedDecision`(`decisionSourceRun=None`) 및 `policy={}` 입력(**[높음-3]**), ④ 분류·이상 탐지(`fieldConfig` 활성) 프로젝트의 현장 불량 60개 확인 후 가린 영역 검사(**[중간-1]**), ⑤ 분할·이상 탐지의 `validation-only.json` 빠른 경로 `validation_metrics`(**[중간-2]**), ⑥ 첫날 기준 맞춤(`calibration.preview`)의 가린 영역 `before`/`after` 수치 고정 시험, ⑦ 내보낸 모델 패키지 `predict.py`의 가린 영역 실행 시험(**[낮음-1]**) |

### 항목 7. 불필요하게 복잡하거나 사소하게 어긋난 부분

1. `inspection_region.outlived_record`(`backend/api/v2/inspection_region.py:292-302`)가 원장 기록(`mes.decisions`)을 억지로 검사 사진 사전으로 바꿔 `outlived_pass`에 위임하면서 `carriedDecision`과 `policy={}` 규약 차이(**[높음-3]**)가 생겼습니다. 정규화된 `(자동 합격 여부, 판정 당시 영역 요약값 알려짐 여부, scored_digest)`를 직접 `outlived()`에 묻는 편이 단순하고 안전합니다.
2. `inspection.csv_chunks`(`backend/api/v2/inspection.py:1168-1172`)에서 `region_state == {}`(영역을 한 번도 쓰지 않은 프로젝트)일 때마다 `select 1 from photos where json_type(result, '$.inspectionRegion')='object' limit 1`로 모든 사진 JSON을 훑습니다. 영역을 한 번이라도 저장한 프로젝트는 `inspectionRegion` 또는 `inspectionRegionHistory`가 남으므로 불필요한 스캔입니다.
3. 설계 보고서 `docs/rebuild/ft-regionalign-1-2026-12-22.md:73`에 새 열 이름이 `지금 합격으로 내보내지 않는 이유`(`은` 누락)로 한 곳 오기되어 있습니다. 실제 코드(`backend/api/v2/report_cover.py:34`), 설명서(`docs/manual/quality.md:430`), 문구 대조 시험(`web/src/manualPhrases.test.ts:58`)은 모두 `지금은 합격으로 내보내지 않는 이유`로 일치합니다.
4. `web/src/screens/operation/PassCriterionCard.tsx:41-45`에서 `different`가 `false`이고 `regionHold === 'inspection_region_hidden'`일 때 JSX가 `<p>` 첫머리에 불필요한 공백 한 칸을 만듭니다(화면에서는 축약되나 DOM 텍스트에 앞 공백이 남음).

---

## 3. 검증하지 않은 항목 및 실행 기록

- **실행한 시험(로컬 Mac, `mvl`)**: `python -m pytest backend/tests/test_region_hidden.py -rxX` — **90 passed, 4 xfailed, 0 failed, 0 skipped (13.51s)**. (위 4개 `xfail` 노드 ID 외 실패 없음.)
- **실행하지 않은 항목**: 작업 지시(정적 검토 위주, 필요 시 `mvl` 단일 파일)에 따라 전체 백엔드 시험(`scripts/rebuild/run_backend_tests.sh`), 개발 서버(`mvr`) 시험, 웹 단위 시험(`vitest`), 브라우저 E2E 시험(`playwright`), 실제 모델 학습·추론은 실행하지 않았습니다.
- **미병합 연동 브랜치**: `pass_stops` 브랜치(`decision_records.show_verdict` 및 웹훅 발송 차단)와 라인 `Idempotency-Key` 재전송 브랜치의 코드는 현재 브랜치(`cd0b0d198`)에 없으므로 실제 병합 뒤 통합 동작은 확인하지 못했습니다.
- **환경 상태**: 로컬 Mac과 개발 서버에 시작해 둔 백그라운드 프로세스나 `mvr` 서버 체크아웃은 없습니다.
