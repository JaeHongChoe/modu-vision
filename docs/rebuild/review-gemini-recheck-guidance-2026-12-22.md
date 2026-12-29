판정: 보류 — 설계 문구·계산식·모듈 경계 조건을 수정하기 전에는 제품에 연결하지 마십시오.
검토 결과 치명 3건, 중대 7건, 경미 4건(총 14건)의 오해·과장 약속·수치 오류가 확인되었으며, 특히 설계 이후 확정된 3가지 제품 결정(시험 사진 전용 저장 평가, 이번 배포의 라인 자동 합격 미제공, 촬영 미입증 라인 기록 합격 불인정)과 정면으로 충돌합니다.
핵심 순차 검정 수치(97·127·158개)와 음이항 분포 표 자체는 정확하나, G2의 미확인 사진 분모 포함식(25배 왜곡), G5의 무검토 불합격 연타 유인, `routes._evidence_view`의 `fieldConfig` 누락, 0건의 '확인할 수 없음' 오표시는 현장 인력·일정 계획을 그르치므로 선행 수정이 필수입니다.

---

## 검토 범위와 기준

- 검토 대상 문서: [`docs/rebuild/design-recheck-guidance-2026-12-22.md`](design-recheck-guidance-2026-12-22.md) (521줄)
- 검토 대상 모듈 및 시험: [`backend/api/v2/evidence_outlook.py`](../../backend/api/v2/evidence_outlook.py) (170줄), [`backend/tests/test_evidence_outlook.py`](../../backend/tests/test_evidence_outlook.py) (240줄)
- 대조한 제품 코드: `sequential_gate.py`, `field_evidence.py`, `designation.py`, `calibration.py`, `routing_forecast.py`, `localization_gate.py`, `drift_watch.py`, `inspection_region.py`, `inspection.py`, `line_inference.py`, `routes.py`, `store.py`, `report_cover.py` 및 화면·문구(`messages.ts`, `messages.evidence.ts`, `ReviewMode.tsx`, `LineReview.tsx`, `RoutingForecast.tsx`, `DesignateDialog.tsx`, `ProjectSettings.tsx`, `criteriaDraft.ts`, `auto-pass.md`, `inspector.md`).
  - 참고: 검토 요청에 적힌 `backend/api/v2/review_counts.py`는 현재 저장소에 없으며, 예상 재검량과 집계는 `routing_forecast.py`와 `inspection_counts.py`에 있습니다.
- 설계 이후 확정된 3가지 제품 결정(이하 **결정 (a)·(b)·(c)**):
  - **(a)** 저장 평가 조건은 아무것도 선택하지 않은 `시험 사진`으로만 충족하며 `검증 사진`으로는 절대 충족하지 않습니다.
  - **(b)** 이번 배포의 라인 경로(`POST /models/{model_id}/infer`)는 자동 합격이 허용된 뒤에도 `합격`으로 답하지 않으며, 모든 합격 후보는 사람이 확인합니다.
  - **(c)** 촬영이 입증되지 않은 라인 기록은 사람이 합격시켜도 `합격`이 되지 않습니다.
- 재현 시험 파일: [`backend/tests/test_review_gemini_recheck_guidance_2026-12-22.py`](../../backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py) (`xfail(strict=True)` 5건).

---

## 1. 심각도순 지적 사항 (총 14건: 치명 3, 중대 7, 경미 4)

### F1. [치명] 결정 (b) 위반 — 이번 배포에서 라인 경로는 자동 합격이 열려도 `합격`으로 답하지 않으나, 안내 전반과 라인 전용 프로젝트 화면이 라인 자동 합격을 약속합니다

- **품질 관리자가 오해하게 되는 점**: 장비(PLC)를 연동한 라인 전용 프로젝트의 품질 관리자가 1쪽 안내문과 G1·G2·G5·G8을 읽고, 검사자를 배치해 몇 주간 불량 97개를 확정하면 라인 API가 자동으로 `합격`을 돌려줄 것으로 계획합니다. 그러나 결정 (b)에 따라 이번 배포에서는 97개를 채워 자동 합격이 허용되어도 라인의 모든 합격 후보는 계속 `재검`으로 대기합니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:3-15` (1쪽 전체에 폴더·실시간 검사와 라인 판정의 차이 미기재)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:90` (`라인: 장비가 보내는 partId에 실제 부품 번호를 넣으십시오`)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:151-165` (G2: 지나갈 부품 수의 적용 대상이 폴더·실시간 검사임을 밝히지 않음)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:207-209` (G3: `모델은 이 사진을 합격 후보로 보았습니다. 보류 때문에 사람이 확인합니다` — 라인에서는 보류가 없어도 사람이 확인합니다)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:326` (G5: `라인만 쓰는 프로젝트에 단추 대신…` — 라인 전용 프로젝트에 자동 합격 진행 막대와 불량 확정 유도를 유지)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:346, 371, 377, 405-407` (G6·G7·G8의 `열립니다`, `허용 후 사람이 확인할 양`, `따로 묻지 않고 자동 합격을 허용합니다`)
  - `backend/api/v2/line_inference.py:389-456` (현행 코드에서는 조건 충족 시 `automaticPass`가 `True`가 될 수 있어, 결정 (b) 적용 시 이 경로와 안내가 함께 바뀌어야 합니다)
  - `web/src/messages.evidence.ts:98` (`"...자동 합격이 열립니다."`)
- **바로잡은 문장**:
  - **1쪽 상단 추가**: `이번 배포의 자동 합격은 폴더 검사와 실시간 검사에만 적용합니다. 라인 판정은 조건을 충족해 자동 합격이 허용된 뒤에도 합격으로 답하지 않으며, 모든 합격 후보를 사람이 확인합니다.`
  - **G3 둘째 줄(라인 기록 전용)**: `모델은 이 사진을 합격 후보로 보았지만, 이번 배포의 라인 판정은 자동 합격을 사용하지 않으므로 사람이 확인합니다.`
  - **G5·G1(라인 전용 프로젝트)**: `이번 배포에서 라인 판정은 현장 불량 부품을 확정해도 자동으로 합격하지 않습니다. 라인만 쓰는 프로젝트에서는 이 수치를 자동 합격 준비 일정으로 계획하지 마십시오.`
  - **G7(`DesignateDialog.tsx` 포함)**: `이 예상은 폴더 검사와 실시간 검사의 기준입니다. 이번 배포의 라인 판정에서는 합격 후보도 모두 사람이 확인합니다.`

---

### F2. [치명] 잘못된 행동 유인 (G5) — `자동 불합격 확인` 단추와 무제한 즉시 불합격(`NG`) 확정이 맞물려, 과검출된 양품 97장을 보지 않고 `F` 키로 연타하면 거짓 현장 근거로 자동 합격이 열립니다

- **품질 관리자가 오해하게 되는 점**: G5는 남은 조건 표 바로 아래에 `자동 불합격 확인` 단추를 두고 `사람이 불량으로 확정하면 재검에서 확정한 불량과 같은 방법으로 셉니다`라고 안내합니다. 이전에는 빠른 `NG`가 “부품을 내보내지 않는 안전한 쪽”이었지만, 이제 `NG` 확정이 자동 합격 개방 크레딧을 얻는 수단이 되면서 안전 방향이 뒤집힙니다. 작업자나 관리자가 97개를 빨리 채우려고 자동 불합격 목록에서 모델이 잘못 불합격시킨 **양품** 97장을 보지 않고 `F` 키로 연타하면, 가짜 불량 97개가 현장 근거(`caught`)로 쌓여 자동 합격이 열리고 동시에 `calibration.refresh_safety`의 과검출 정지 장치까지 무력화됩니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:293-330` (G5 단추 및 문구)
  - `backend/api/v2/inspection.py:2101-2112` (`MIN_VISIBLE_MS = 400`, `refuse_hasty_pass`는 `passing=True`일 때만 0.4초 하한을 검사하며 `NG`는 즉시 허용)
  - `backend/tests/test_review_pace_2026_12_20.py:86, 134, 166` (120ms/150ms `NG` 확정이 HTTP 200으로 수락되고, 기본 `secondCheckPercent`는 0%)
  - `web/src/screens/inspection/ReviewMode.tsx:568-575` (`F` 키 한 번으로 `NG` 확정 가능; `P`와 달리 이중 확인 절차 없음)
  - `backend/api/v2/field_evidence.py:744-746, 807` (`truth == "NG"`이고 `wouldPass == False`이면 `caught += 1`)
  - `backend/api/v2/calibration.py:362-395` (`refresh_safety`는 불합격 표본이 `OK`로 뒤집힐 때만 자동 불합격을 정지)
- **바로잡은 조치 및 문장**:
  - **제품 방어 선행**: G5의 `자동 불합격 확인` 단추를 연결하기 전에 (1) 현장 근거로 세는 `NG` 확정에도 `MIN_VISIBLE_MS`(최소 표시 시간) 검사를 적용하고 API에서 `visibleMs` 누락 시 경고·제외하거나, (2) 자동 불합격에서 확정한 불량은 2인 확인(`secondCheckPercent > 0`)을 거치기 전까지 `caught`에 반영하지 않는 가드가 필요합니다.
  - **문장 보완**: `자동 불합격을 그대로 불량으로 확정하면 과검출된 양품이 불량 근거로 잘못 들어가, 실제로 불량을 충분히 시험하지 못한 채 자동 합격이 열릴 수 있습니다. 또한 과검출 중지 알림도 작동하지 않습니다.`

---

### F3. [치명] G2 계산식 오류 — 분모 `T`에 미확인(`재검` 대기) 사진을 넣고 `waitingForReview` 조건에 기대어, 새 검사 묶음을 올리는 순간 예상 부품 수가 25배 부풀려집니다 (`test_f3` 재현)

- **품질 관리자가 오해하게 되는 점**: 200개 부품을 모두 확인해 불량 10개(관측 비율 5%, 남은 `K = 87개`, 평균 예상 `1,740개`)가 쌓인 상태에서 새 검사 회차로 사진 4,800장을 올리기만 하면, 아직 한 장도 확인하지 않았는데도 G2가 예상 검사 부품 수를 `1,740개`에서 **`43,500개`**(25배)로 뛰게 만듭니다. 관리자는 불량률이 갑자기 0.2%로 떨어진 줄 알고 인력·일정을 25배 과다 편성하게 됩니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:168, 191-193` (`T: assignments 전체를 unified_bundles로 묶어 셉니다. 확정하지 않은 사진도 포함합니다`, `C = field_count(gate) - misses`)
  - `backend/api/v2/field_evidence.py:787, 806-810` (`waitingForReview`는 미확인 사진 뒤에 **이미 확정된 불량**이 나타날 때만 설정됩니다)
  - `backend/api/v2/evidence_outlook.py:110-138` (`observed(10, 5000)` 및 `parts_to_inspect(87, ..., 1)`)
  - 재현 시험: `backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py::test_f3_g2_unreviewed_uploads_inflate_parts_to_inspect` (`xfail(strict=True)`)
- **바로잡은 계산식**:
  - `T`에 미확인 `held` 대기 사진을 넣지 마십시오. 보류 중(전량 재검) 구간에서 관측 비율의 분모는 **확인·마감이 끝난 도착 순서 앞부분(completed prefix)의 제외되지 않은 묶음 수**여야 합니다. 또는 `미확인 사진이 1장이라도 남아 있으면` `waitingForReview` 여부와 무관하게 비율 갱신을 멈추고 마지막 완료 회차까지의 `(C, T)`를 쓰거나 `계산하지 않음`으로 내려야 합니다.

---

### F4. [중대] 결정 (a) 위반 — 저장 평가 조건은 아무것도 고르지 않은 `시험 사진`으로만 충족되나, 안내문 1쪽·G6·G7이 `평가 사진`·`검증 사진`을 조건 충족 수단처럼 서술합니다

- **품질 관리자가 오해하게 되는 점**: 관리자가 모델의 `검증 사진` 30장 이상에서 놓친 불량 0장을 확인하고 현장 불량 97개를 모으려 하지만, 결정 (a)에서는 `검증 사진`이 저장 평가 조건을 절대 충족하지 못합니다. 또한 기본 분할(`store.py:387`: 전체 30장 이상일 때 `train 70% / val 15% / test 15%`)에서 **시험 불량 사진 30장**을 확보하려면 프로젝트에 **불량 사진 약 200장 이상**이 있어야 합니다(30장 미만이면 `test` 비율이 0%입니다).
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:11` (`평가에 쓴 불량 사진이 30장 이상이고…`)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:336-348` (G6: `저장 평가가 부족하면…`)
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:362, 368-375` (G7: `{시험|검증} 사진 {n}장으로 계산한 예상입니다` — `검증`일 때 자동 합격 불가 사실을 알리지 않음)
  - `backend/api/v2/designation.py:926-955` (현행 `stored_pass_facts`는 `val`과 `test` 중 큰 쪽을 허용하므로 결정 (a)와 불일치)
  - `backend/api/v2/store.py:387` (`ratios = {"train": 0.70, "val": 0.15, "test": 0.15} if with_test else {"train": 0.75, "val": 0.25, "test": 0.0}`)
- **바로잡은 문장**:
  - **1쪽 1번**: `저장 평가를 먼저 충족합니다. 모델이나 판정 기준을 고르는 데 쓰지 않은 시험 사진 가운데 불량 사진이 30장 이상이고, 놓친 불량과 양품으로 오분류한 불량(검출·분할은 위치를 찾지 못한 불량 사진 포함)이 0장이어야 합니다. 검증 사진으로는 이 조건을 충족할 수 없습니다. 기본 15% 분할에서는 프로젝트에 불량 사진 약 200장 이상이 있어야 시험 불량 사진 30장이 배정됩니다.`
  - **G7(`검증` 사진 기준일 때 덧붙임)**: `이 수치는 검증 사진으로 계산했습니다. 검증 사진은 저장 평가 조건을 충족하는 근거로 인정되지 않습니다.`

---

### F5. [중대] 결정 (c) 미반영 — 촬영이 입증되지 않은 라인 기록은 사람이 합격시켜도 `합격`이 되지 않으나, G1·G3·설명서 연결 문구가 이를 안내하지 않습니다

- **품질 관리자가 오해하게 되는 점**: 현행 `line_inference.py`와 `LineReview.tsx`, `inspector.md`는 사진이 보관되지 않았거나 읽을 수 없는 라인 기록에도 `부품을 직접 확인했습니다` 체크와 메모만으로 `합격으로 확정`할 수 있게 되어 있습니다. 결정 (c) 이후에는 사람이 합격시켜도 촬영이 입증되지 않은 기록은 `합격`이 되지 않으므로, G1에서 “왜 재검을 마쳐도 확인 대기가 풀리지 않는지”와 G3에서 “왜 이 라인 기록은 합격으로 바꿀 수 없는지” 설명이 필요합니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:85-88, 108-111, 209, 217, 226`
  - `backend/api/v2/line_inference.py:782-797, 899-907` (`basis == "part"`일 때 `partChecked` + `note`로 `OK` 허용)
  - `web/src/screens/inspection/LineReview.tsx:143, 159, 347`
  - `docs/manual/inspector.md:18, 22`
  - `backend/api/v2/field_evidence.py:744-755, 787` (`fieldAssignment`가 붙은 기록이 `pending` 상태로 남으면 뒤따르는 모든 확정 불량의 `caught` 증가를 막음)
- **바로잡은 문장**:
  - **G1 세지 않은 이유/주의 추가**: `촬영이 입증되지 않은 라인 기록은 사람이 합격으로 판정해도 합격이 되지 않습니다. 이런 기록이 확인 대기 상태로 남아 있으면 뒤따르는 불량도 집계하지 못하므로 먼저 처리 상태를 확인하십시오.`
  - **G3(촬영 미입증 라인 기록)**: `이 기록은 촬영이 입증되지 않아 사람이 확인해도 합격으로 확정할 수 없습니다.`
  - **연결 작업 추가**: 통합 시 `docs/manual/inspector.md:18`의 사진 없는 라인 기록 합격 안내를 결정 (c)에 맞게 함께 수정해야 합니다.

---

### F6. [중대] G1·G2의 `현장 근거로 센 불량 {C}` 정의 충돌 및 `evidence_outlook.py` 계산 경계 오류 3건 (`test_f6` 2건 재현)

- **품질 관리자가 오해하게 되는 점**:
  1. **같은 이름, 다른 숫자**: 같은 자동 합격 카드에서 G1은 `현장 근거로 센 불량: {C}개`를 `field_count(gate)`(`caught + missed`)로 정의하지만, G2는 `현장 근거로 센 불량은 {C}개입니다`를 `field_count(gate) - misses`(`caught`)로 정의합니다. 놓친 불량이 2건 있고 `caught`가 0개인 경우, G1은 `2개`라고 쓰는데 바로 아래 G2는 `현장 근거로 센 불량이 없어 비율을 알 수 없습니다`라고 써서 앞뒤가 모순됩니다.
  2. **평균이 상한(`high`)을 초과**: `evidence_outlook.parts_to_inspect`는 `expected`에 `math.ceil(defects / (rate * share) - 1e-9)`를 쓰면서 `low`·`high`에는 음이항 분포 분위수(`nbinom.ppf`)를 씁니다. 높은 불량률(`p^defects >= 0.975`)에서 `expected > high`가 발생합니다(예: `parts_to_inspect(1, 0.98, 1)` → `low=1, expected=2, high=1`). 또한 설계 30줄은 표 열 이름을 `평균`이라 쓰지만 `math.ceil`은 올림값입니다(예: `parts_to_inspect(1, 0.6, 1)` → 실제 평균 1.67, 반환값 2).
  3. **극소 표본 가드 누락 및 장시간 정지**: 설계 G2 170줄은 `불량 5개 미만 또는 기록 3일 미만`일 때 계산하지 않는다고 적었지만 `evidence_outlook.observed`·`parts_to_inspect`에는 최소 개수(`>= 5`)와 일수 매개변수가 없어 `observed(1, 10)`에도 유한 범위를 돌려줍니다. 또한 `MOST = 10_000_000`, `RAREST = 1e-9` 조합(`parts_to_inspect(10_000_000, 1e-9, 1)`)은 `scipy.stats.nbinom.ppf` 연산을 수 분 이상 정지시킵니다(로컬 단일 프로세스 확인에서 2분 이상 미종료로 취소).
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:30, 72, 129, 151, 169, 170, 192`
  - `backend/api/v2/evidence_outlook.py:29-32, 110-115, 121-138`
  - 재현 시험:
    - `backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py::test_f6_g2_caught_formula_contradicts_g1_field_count_after_a_miss` (`xfail(strict=True)`)
    - `backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py::test_f6_parts_to_inspect_expectation_exceeds_upper_bound_at_high_defect_rate` (`xfail(strict=True)`)
- **바로잡은 계산·문구**:
  - G2에서 `caught`를 쓸 경우 이름을 `놓은 불량을 제외하고 포착한 불량 {caught}개`로 G1의 `현장 근거로 센 불량 {C}개`와 명확히 구분하거나, 비율 분자는 전체 결함 `(caught + missed)`로 쓰되 남은 수 `K`와 일관되게 분리해 적습니다.
  - `parts_to_inspect`에서 `expected`는 `round` 또는 `float` 평균을 표기하고 `low <= expected <= high` 불변식을 강제(`min(high, max(low, ...))`가 아니라 분위수 정의 정합성 확인)하며, `parts_to_inspect`에 현실적 상한(예: `defects / (rate.low * share.low)` 상한)을 두어 연산 정지를 막고, `count < 5`·`days < 3` 가드를 모듈이나 호출 규약에 명시하고 시험합니다.
  - 30줄 표 머리를 `평균(올림)`으로 바꾸거나 소수 반올림으로 통일합니다.

---

### F7. [중대] `evidence_outlook.grouping([], field=0)`이 `None`을 반환해 운영 첫날의 정상 `0장 / 0개 / 0개`를 `확인할 수 없음`으로 오표시합니다 (`test_f7` 재현)

- **품질 관리자가 오해하게 되는 점**: 방금 운영 모델로 지정해 아직 확정 불량이 0건인 정상 프로젝트에서 G1이 세 줄 모두 **`확인할 수 없음`**으로 표시되어, 관리자는 집계 장애나 설정 누락으로 오인합니다. 덧붙여 (1) `grouping`이 `photoHash`로 중복 제거하므로 같은 파일을 4개 회차에 올려 확정한 경우에도 `photos=1, parts=1`로 축소되어 “왜 4장이 1개로 묶였는지” 보이지 않으며, (2) `field_evidence.summarize`(`field_evidence.py:715-716`)는 미확정 `REJECTED_STREAM` 행을 `unified_bundles` 전에 제외하는 반면 G1(128줄)과 `test_evidence_outlook.py:182`는 전체 `assignments`로 묶어, 미확정 자동 불합격이 두 묶음을 다리로 이으면 `M=1, C=2`(놓친 불량 0건인데 `C > M`)가 될 수 있습니다.
- **근거 파일 및 줄 번호**:
  - `backend/api/v2/evidence_outlook.py:153-170` (`if not sizes: return None`, `part_of.setdefault(photo, part)`)
  - `backend/tests/test_evidence_outlook.py:163, 182` (빈 목록 `[]`을 `None`으로 고정)
  - `backend/api/v2/field_evidence.py:715-716`
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:69-72, 127-130`
  - 재현 시험: `backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py::test_f7_grouping_zero_confirmed_defects_returns_none_unknown_instead_of_zero` (`xfail(strict=True)`)
- **바로잡은 계산·규칙**:
  - `confirmed == []`이고 `field == 0`인 정상 빈 집합은 `Grouping(photos=0, parts=0, largest=0, field=0)`을 반환하고, `confirmed is None`이나 누락·충돌 키가 있을 때만 `None`을 반환합니다.
  - 사진 식별 키는 `photoHash`가 아니라 `decisionId`를 쓰고, `unified_bundles`는 `summarize`와 동일하게 미확정 `REJECTED_STREAM`을 제외한 집합에 적용합니다.

---

### F8. [중대] `routes._evidence_view`가 `fieldConfig`를 제거하므로, G4 설계대로 `PassEvidence.tsx`와 `report_cover.field_bar`에 `field_count(ev)`를 연결하면 정상 운영 모델도 전부 “합격선 없음”으로 오표시됩니다 (`test_f8` 재현)

- **품질 관리자가 오해하게 되는 점**:
  1. **정상 모델을 “집계 대상 아님”으로 오표시**: `routes._evidence_view`는 응답에서 `fieldConfig`를 제거합니다. 설계 269-271줄대로 `field_count`를 `ev`에 그대로 적용하면, 합격선이 있고 현장 불량 12개가 쌓인 정상 모델까지 모두 `None`(“합격선이 없어 현장 근거를 세지 않았습니다”)으로 표시됩니다.
  2. **“모름”이 `0`으로 변환됨**: 반대로 `gate["reason"] == "unverifiable_inputs"`(학습 사진 SHA-256 목록을 검증할 수 없음, `field_evidence.py:989, 1044-1055`)나 `fieldEvidence["deletedReview"] == True`(`field_evidence.py:1001`)일 때는 집계 자체가 불완전한데도 `field_count(gate)`가 `None`이 아닌 유한 정수 **`0`**을 돌려줍니다. 또한 현행 `routing_forecast.py:309`와 `routes.py:2813`은 값 누락 시 `0`으로 대체합니다.
  3. **원인 혼동**: `field_count(gate)`는 `no_training_pass_cutoff`뿐 아니라 `normal_label_changed`, `patch` 모델, 구버전 모델에서도 `None`을 반환하므로, `None`을 곧바로 “합격선이 없음”으로 번역하면 원인이 틀립니다.
  4. **기존 시험 미포함 구간**: `report_cover.model_cover`의 `basis` 행 `"현장 확인"`(`report_cover.py:893-907`)은 `test_the_report_shows_no_field_evidence_without_a_pass_line`(`field_bar`만 검증)이 덮지 못합니다.
- **근거 파일 및 줄 번호**:
  - `backend/api/v2/routes.py:2747, 2812-2831` (`fieldConfig` 미포함, `n = facts.get("independentDefects", 0)`)
  - `backend/api/v2/evidence_outlook.py:141-150`
  - `backend/api/v2/field_evidence.py:989, 1001, 1044-1055`
  - `backend/api/v2/routing_forecast.py:309`
  - `backend/api/v2/report_cover.py:521, 893-907`
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:269-271`
  - 재현 시험: `backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py::test_f8_field_count_returns_none_on_operating_evidence_view_used_by_report_and_ui` (`xfail(strict=True)`)
- **바로잡은 조치**:
  - `routes._evidence_view`에 명시적인 불리언 필드(예: `fieldEvidenceTracked: bool`, 사유 구분 포함)를 추가하고 `field_count`가 이를 읽도록 하거나, `_evidence_view` 호출 전에 원본 `gate`에서 `field_count`를 계산해 넘깁니다.
  - `unverifiable_inputs`와 `deletedReview`처럼 완전성을 확인할 수 없는 상태는 `field_count`가 `0` 대신 `None`을 돌려주도록 구분합니다.

---

### F9. [중대] 기존 코드 게이트 누락으로 인한 과장 약속 — 97·127·158개를 채워도 자동 합격이 계속 닫혀 있는 5가지 조건을 안내가 빠뜨립니다

- **품질 관리자가 오해하게 되는 점**: 1쪽과 G6·G8은 “저장 평가 30장 이상 0놓침 → 현장 불량 97/127/158개”만 충족하면 자동 합격이 열리는 것처럼 서술합니다. 그러나 실제 코드에서는 다음 조건 중 하나라도 걸리면 97개(또는 127·158개)를 채워도 자동 합격이 열리지 않습니다.
  1. **운영 모델 지정 선행**: 운영 모델로 지정하지 않은 모델의 `비운영 검사`(`spec["trial"]`, `inspection.py:631, 798`)는 현장 근거를 0개도 쌓지 않습니다.
  2. **재지정(`reentry`)의 추가 조건**: 이전에 쓰던 모델을 다시 지정하면 새 코호트에서 97개뿐 아니라 **확정 양품 1개 이상(`confirmedGood >= 1`)**이 필요하며, **놓친 불량이 1건이라도 생기면(`fresh["missed"]`) 127개를 채워도 재진입이 계속 막힙니다**(`field_evidence.py:363-364`). 이는 1쪽 14줄(`양품을 많이 확인해도 이 수는 줄지 않습니다`)만 읽는 관리자가 예상하지 못하는 조건입니다.
  3. **검출·분할의 위치 게이트 및 승인 사전 학습 가중치**: `localization_gate.py:32-55`는 `found > total * 0.1`(`sufficient_localization`)과 `PINNED_WEIGHTS` SHA-256 일치(`scratch_initialization`)를 요구하며, 저장 평가의 `위치를 찾지 못한 불량 사진 0장`도 필요합니다(`designation.py:1007-1010`). 1쪽 11줄은 분류 기준만 적었습니다.
  4. **이전 기준의 보류(`_otherStops`)와 표본 외 변화 감지 보류 놓친 불량(`unmeasured_pass_miss`)**: 같은 모델의 이전 합격선·검사 영역에서 발생한 `overdue_audit`이나 `confirmed_pass_miss`, `drift_hold` 중 표본 밖에서 놓친 불량(`field_evidence.py:257, 339, 770`)은 새 코호트에서 127·158개를 채워도 풀리지 않습니다.
  5. **변화 감지 보류 수동 해제 및 검사 영역 재평가**: `drift_watch.py:150` 보류는 수치가 회복되고 97개를 넘겨도 담당자가 사유를 입력해 직접 해제하기 전까지 유지되며, 검사 영역 변경(`inspection_region.py:466`)은 새 영역 재평가 전까지 보류됩니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:11-15, 37-39, 346, 405`
  - `backend/api/v2/field_evidence.py:235, 240-263, 339-346, 363-364, 770, 989`
  - `backend/api/v2/localization_gate.py:32-55`
  - `backend/api/v2/designation.py:926-955, 1007-1013`
  - `backend/api/v2/inspection_region.py:466`, `backend/api/v2/drift_watch.py:150`
  - `web/src/messages.evidence.ts:98`
- **바로잡은 문장**:
  - **1쪽 순서**: `0. 운영 모델로 먼저 지정합니다(비운영 검사는 세지 않습니다). 1. 저장 평가(시험 불량 30장 이상, 놓친 불량·양품 오분류·미검출 위치 0장, 검출·분할은 승인된 사전 학습 가중치 충족)… 2. 현장 확인… (재지정 시에는 새 불량 97개, 새 놓친 불량 0건, 확정 양품 1개 이상이 모두 필요합니다. 이전 기준의 점검 기한 초과·변화 감지 보류·검사 영역 보류가 남아 있으면 별도 해소 전까지 열리지 않습니다.)`
  - **`evidence.progress`**: `…자동 합격이 열립니다`를 `다른 보류(변화 감지·이전 기준 중지·검사 영역·점검 기한 초과 등)가 없으면 폴더·실시간 검사에서 자동 합격이 허용됩니다`로 바꿉니다.

---

### F10. [중대] G1의 3단계 수치(`N → M → C`) 추적 누락 및 내부 모순 — `N`에도 못 들어오는 5가지 경로와 묶음 오염 규칙이 빠져 있어 관리자가 어떤 확정이 세어질지 예측할 수 없습니다

- **품질 관리자가 오해하게 되는 점**: G1은 `N → M → C` 세 줄을 보여 주며 차이의 이유를 나열하지만, 다음 항목 때문에 실제로는 `N` 자체가 예상보다 작거나, `M`이 통째로 탈락하는데 설명이 맞지 않습니다.
  1. **논리 모순 (`이전 판정을 이어받음`, 86줄)**: G1 127줄은 `N`을 `field_evidence.confirmed`이고 불량인 행으로 정의합니다. 그런데 `field_evidence.confirmed`(`field_evidence.py:615-620`)는 `_direct(row)`(`decisionSourceRun is None and carriedDecision is None`)를 이미 요구합니다. 따라서 이어받은 판정은 `N`과 `M`에서 이미 빠져 있어 `M - C`의 이유로 나타날 수 없습니다.
  2. **`N`에조차 들어오지 못하는 5가지 경로 미기재**: (i) `비운영 검사`(`inspection.py:631`), (ii) 모델에 `fieldConfig`가 없는 경우(`no_training_pass_cutoff`, `normal_label_changed`, 학습형 화질 개선 등, `inspection.py:1469-1479`), (iii) 검사 도중 지정·역할·기준 변경(`crossed`, `role_changed`, `rule_changed`+`NG`, `inspection.py:745-755`), (iv) 처리 실패·박스 한도 초과(`truncated`)로 `NG` 마감한 사진(`fieldAssignment` 없음), (v) 같은 운영 모델에서 합격선 상향(`calibration`)이나 검사 영역 수정으로 `key`가 바뀐 이전 확정 사진(`field_evidence.py:172`의 `key`).
  3. **묶음 전체 오염**: 한 묶음 안에 `excluded` 사진(이전 모델 현장 근거 재사용 `priorFieldEvidence`/`inheritedInputs` 포함, `field_evidence.py:1049-1056`)이 1장만 섞여도 묶음 전체가 `bundle["excluded"] = True`로 탈락하며(`field_evidence.py:725`), 한 묶음에 `"unsampled"` 사진이 1장만 섞여도 전체가 `caught`에서 빠집니다(`field_evidence.py:807`). G1 84-85줄은 사진 한 장의 이유로만 설명합니다.
  4. **삭제된 검사의 대기 사진(`deletedReview`)**: `field_evidence.py:1001`의 `deletedReview`가 참이면 앞선 미확인 사진이 삭제된 검사에 있어 `waitingForReview`로 열 수조차 없는데 G1 87줄에 언급이 없습니다.
  5. **재지정 중 누적 `C` 혼동**: 재지정(`reentry`) 대기 중에도 `field_count(gate)`는 누적 전체 수(예: 110개)를 반환하고 실제 판문은 `reentryEvidence`(예: 0/97개)를 봅니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:67-93, 127-132`
  - `backend/api/v2/field_evidence.py:172, 615-620, 725, 730-731, 744-755, 770, 807-810, 1001, 1049-1056`
  - `backend/api/v2/inspection.py:631, 745-755, 1469-1479`
- **바로잡은 설계**:
  - G1의 `세지 않은 이유`를 **(가) `N`에 들어오지 못한 확정 사진(위 5가지)**과 **(나) `M`에서 `C`로 갈 때 빠진 묶음(묶음 오염·두 사람 확인·삭제 검사 대기·재지정 코호트 분리)** 두 단으로 나누고, `이전 판정을 이어받음`은 (가)로 옮깁니다.

---

### F11. [경미] G4의 실행 불가능한 조치 안내 및 경계 불량 사진 조작 유인

- **품질 관리자가 오해하게 되는 점**: G4 234줄은 ‘확인으로 보낼 양품 비율’이 100%인 모델에 `프로젝트 설정에서 비율을 낮추고 다시 학습하십시오`라고 지시합니다. 그러나 `ProjectSettings.tsx`에서 해당 입력칸은 **이상 영역(`anomaly`) 프로젝트에서만 표시**(`{anomaly && ...}`)되며 양품·불량 분류(`goodbad`) 프로젝트에서는 읽기 전용 문구만 보입니다. 또한 G4 230줄이 최저 점수 학습 불량 사진의 이름을 직접 알려주면, 합격선을 얻으려고 진짜 경계 불량을 양품으로 바꾸거나 삭제해 재학습하려는 유인이 생깁니다(설계 236줄에 경고 문장은 있으나 제품이 차단하지 않습니다).
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:222, 230-236`
  - `web/src/screens/access/ProjectSettings.tsx:480-482, 558-595`
  - `web/src/screens/access/criteriaDraft.ts:81` (`...(anomaly && shareValid ? { share: shareRate } : {})`)
- **바로잡은 문장**:
  - 양품·불량 분류(`goodbad`) 프로젝트일 때는 `프로젝트 설정에서 바꿀 수 있는 항목이 아닙니다. 관리자에게 프로젝트의 확인 양품 비율 설정을 확인해 달라고 요청하십시오.`로 분기합니다.
  - 막은 사진의 이름표 변경·삭제 시에는 사유 입력 및 관리자 기록을 남기도록 권장합니다(현재 제품 차단 없음).

---

### F12. [경미] G7의 “1,000장 중 N장” 소표본 해시 추첨 편향 및 `DesignateDialog` 신뢰 구간 숨김

- **품질 관리자가 오해하게 되는 점**: `routing_forecast.routed_counts`는 보류 상태에서 남은 평가 불합격 사진 6장(비공개 데이터 C, 총 25장)에 실제 SHA-256 `reject_sampled` 추첨을 그대로 적용합니다. 6장에 5%를 곱한 기대값은 `0.3장`(합계 `19.3/25 = 772/1,000`, `person_interval95(19, 25, 5) = 571~911/1,000`)인데, 단일 해시 추첨 결과 `0`장이 뽑힐 확률이 73.5%(`760/1,000`, 구간 `549~906`), 1장 이상이 뽑힐 확률이 26.5%(`800+/1,000`)여서 미래 1,000장 예상치가 소수 파일 해시에 따라 흔들립니다. 또한 운영 모델 지정 창(`DesignateDialog.tsx`)은 `variant="dialog"`(`compact=true`)로 `ForecastBasis`를 숨기므로, G7의 한 줄을 덧붙여도 95% 신뢰 구간이 여전히 보이지 않습니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:355-391`
  - `backend/api/v2/routing_forecast.py:121-155, 160-171, 282-292`
  - `web/src/screens/result/RoutingForecast.tsx:236, 266` (`{!compact && <ForecastBasis ... />}`)
  - `web/src/screens/operation/DesignateDialog.tsx:522-526` (`dialog` prop 전달)
- **바로잡은 조치**:
  - 미래 1,000장 예상에는 단일 해시 실현값 대신 기대 표본 비율(`5%`)을 사용한 `772장(95% 범위 571~911장)`을 표시하거나, `DesignateDialog`에서도 `ForecastBasis`의 핵심 범위 한 줄(`549~906장`)을 접힘 밖에 함께 노출합니다.

---

### F13. [경미] 부품 쪼개기 및 목표 완화 유인에 대한 미방어 구간

- **품질 관리자가 오해하게 되는 점**: G1·G2가 “97개 채우기가 너무 멀다”는 압박을 키울 때 (1) 번호 없는 사진을 서로 다른 검사 회차에 나누어 올리거나(시각 유사 묶기는 같은 검사 회차 안, 라인은 24시간 안만 적용), (2) 다른 하위 폴더·임의 `partId`를 부여하거나, (3) `담당자의 확인`을 켜거나, (4) `1%`(496개)로 낮춰 둔 `missRateTarget`을 상한 `5%`(97개)로 다시 완화할 때 제품이 이를 사유 입력·차단 없이 통과시킵니다.
- **근거 파일 및 줄 번호**:
  - `backend/api/v2/field_evidence.py:450-481` (`scope` 및 라인 24시간 제한)
  - `backend/tests/test_evidence_outlook.py:185-202` (`four` 회차 분할 시 4개로 집계)
  - `backend/api/v2/store.py:267` (`require_target_within_default`: 5% 상한은 강제하나 1%→5% 완화는 허용)
  - `backend/api/v2/routes.py:573-574` (`missRateTarget` 변경 시 사유 입력 필드 없음)
  - `docs/manual/auto-pass.md:133` (`확인 창에는 사유를 입력하는 칸이 없습니다.`)
- **바로잡은 조치**:
  - 목표를 더 엄격한 값에서 `5%` 쪽으로 완화할 때에도 `minimumDefects` 완화(`designation.py:1061` 주변의 확인어·사유)와 유사하게 사유 입력을 요구하는 방안을 검토하고, G1·G2에 “회차 분할 업로드로 부품 수를 늘리지 마십시오”라는 문구를 보완합니다.

---

### F14. [경미] 한국어 용어집(`messages.ts`)·단위·조건·비보장 표현 불일치

- **품질 관리자가 오해하게 되는 점**:
  1. **놓친 불량 단위 불일치**: 현재 작업 트리(`b7b1ccc33` 기반)의 `field_evidence.py:803`은 `missed`를 **부품 묶음(`개`)** 단위로 세지만, 설계 G1 72줄은 `놓친 불량 {m}건 포함`이라고 적었습니다(`rc-drift-1` 통합 전에는 `개`여야 합니다).
  2. **`목표 5%`의 대상 생략**: G2 159줄과 G8 405-406줄은 첫 언급에서 `목표 5%`라고만 써서 무엇의 5%인지(불량을 놓칠 수 있는 비율인지, 재검률인지, 과검출률인지) 모호합니다.
  3. **`평균 5개까지`의 구매자 오독 위험**: G8 405줄 `불량 부품 100개마다 평균 5개까지 합격으로 나갈 수 있는 수준`은 단측 95% 신뢰 상한이 5%라는 뜻이지, “평균이 5% 이하로 보장된다”는 뜻이 아닙니다. 약 5%의 확률로 실제 비율이 5%를 넘을 수 있습니다.
  4. **대장 이름 혼용**: G1 89-90줄은 `부품 대장`, G1 100줄은 `촬영 대장`으로 서로 다르게 부릅니다.
  5. **비5% 목표 하드코딩**: G2 158-159줄은 `97개에서 127개`를 고정 예시로 적어, 목표가 2%인 프로젝트(`247개에서 323개`)에서 오해를 부릅니다.
- **근거 파일 및 줄 번호**:
  - `docs/rebuild/design-recheck-guidance-2026-12-22.md:30, 72, 85, 89-90, 100, 158-159, 405-406, 487`
  - `web/src/messages.ts:17-25` (`불량 부품 N개`, `놓칠 수 있는 비율`, `미검률`은 담당자 설정 1곳 전용)
  - `backend/api/v2/field_evidence.py:803`
- **바로잡은 문장**:
  - G1 72줄: 현행 기준 `현장 근거로 센 불량 부품: {C}개 (놓친 불량 부품 {m}개 포함)` (`rc-drift-1` 접수 단위 전환과 동시 배포할 때만 `건` 사용).
  - G1 100줄: `부품 대장`으로 통일.
  - G8 405줄(긴 문장): `조건을 충족하면 따로 묻지 않고 폴더·실시간 검사에서 자동 합격을 허용합니다. 불량을 놓칠 수 있는 비율 목표 {5}%는 현장 근거에서 95% 신뢰수준 상한이 {5}% 이하일 때 허용하는 기준이며, 실제 비율이 {5}% 이하임을 보증하거나 불량 100개마다 최대 {5}개만 합격한다는 뜻이 아닙니다. 실제 비율이 꼭 {5}%라면 불량 100개 중 6개 이상이 합격할 가능성이 약 38%입니다.`
  - G2 158-159줄: 목표 `target`을 매개변수화해 `{97}개에서 {127}개`처럼 계산값으로 표시.

---

## 2. 요청된 6개 검토 항목별 완결 대조표

### 2.1 수치 재검산 결과 (항목 1)

`sequential_gate.py` 공식($f=0.4$, 임계값 $20$, $D = m + \lceil (\ln 20 - m \ln 0.4) / \ln(1 + 0.6p/(1-p)) \rceil$) 및 `evidence_outlook.py`(`nbinom.ppf(0.025/0.975, d, p)`, `calibration.interval95`)로 직접 재검산했습니다.

| 항목 | 설계 수치 | 재검산 결과 | 일치 여부 | 전제 조건 및 문장 명시 여부 |
| --- | --- | --- | --- | --- |
| 목표 5%, 놓친 불량 0 / 1 / 2 | 97 / 127 / 158개 | 97 / 127 / 158개 (`upper95`: 0.04968 / 0.04993 / 0.04978 ≤ 0.05) | 일치 | 독립 부품·이후 무실수 명시. 단, 재지정 `fresh["missed"]`·`drift_hold` 비표본 놓침에서는 127/158개로 열리지 않음(미명시, F9). |
| 타 목표치(0 / 1 / 2 놓침) | 2%→247, 1%→496, 0.5%→996, 0.1%→4,990 (0놓침 기준) | 3%: 163/214/265, 2%: 247/323/399, 1%: 496/649/802, 0.5%: 996/1,301/1,606, 0.1%: 4,990/6,517/8,044 | 일치 | G2 158-159줄이 `97→127` 고정(F14). |
| 97개 도달 부품 수 (5%) | 평균 1,940 / 1,583~2,334 | 1,940 / 1,583~2,334 | 일치 | 고정 불량률·확정률 1·독립·무제외·무중복·무실수 명시. |
| 97개 도달 부품 수 (1%) | 평균 9,700 / 7,875~11,713 | 9,700 / 7,875~11,713 | 일치 | 상동. |
| 97개 도달 부품 수 (0.5%) | 평균 19,400 / 15,741~23,436 | 19,400 / 15,741~23,436 | 일치 | 상동. |
| 97개 도달 부품 수 (0.1%) | 평균 97,000 / 78,670~117,222 | 97,000 / 78,670~117,222 | 일치 | 상동. |
| G2 예시 (`12/1,200`, `K=85`) | 평균 8,500 / 3,910~20,077 | 8,500 / 3,910~20,077 (`interval95`: 0.00518~0.01740) | 일치(단일 예시) | 단, 실제 운영에서 설계의 `T` 정의는 미확인 사진 포함으로 25배 왜곡(F3). |
| G7 (`19/25` → 1,000장당) | 760장 (549~906), 새 로트 86/88=977 | 19/25=760 [549~906], 86/88=977. 기대 표본추출(5%)은 772 [571~911] | 부분 일치 | 단일 SHA-256 추첨 편향(73.5% vs 26.5%) 및 `DesignateDialog` 범위 숨김(F12). |
| G4 구 규칙 임계치 | 119 vs 188 | `cutoffMethod` 변경 119, `allowed >= 1` 188 (`beta.ppf(0.95, 2, 187)=0.02498 <= 0.025`) | 일치 | 설명됨. |
| G8 5%일 때 100개 중 6개 이상 | 약 38% | $P(\text{Binom}(100, 0.05) \ge 6) = 0.3840$ | 일치 | 단, G8 문장이 “평균 5개까지”로 보증처럼 오독 가능(F14). |
| 모듈 대 설계 불일치 | `parts_to_inspect` `평균` vs `math.ceil`, `grouping([], 0)` 0 vs `None`, `observed` 5개/3일 | **설계의 의미가 맞음**(평균이 범위 안에 있어야 함, 운영 첫날 0건은 0이지 모름이 아님, 최소 자료 기준 필요) | 불일치 | F6, F7 참조. |

### 2.2 `evidence_outlook.py` 경계 조건 및 테스트 대조 (항목 2)

| 경계 조건 | 실제 반환값 | “모름” 오표시 / 유한값 누출 | 관련 시험 |
| --- | --- | --- | --- |
| 불량률 `0` 또는 `observed(0, total)` | `None` | 정상(`None`) | `test_evidence_outlook.py` 통과 |
| 운영 첫날 확정 불량 `0` (`grouping([], 0)`) | `None` | **오표시**: 알려진 `0장/0개/0개`를 “모름”으로 숨김 | `test_f7_grouping_...` (`xfail(strict=True)`) |
| 불량률 변화(비정상성) | 감지 로직 없음 | 누적 `C/T`로 유한 범위 반환 | **시험 없음** |
| 극소 표본 (`count=1..4`, 3일 미만) | 유한 `Share`·`Parts` 반환 | 설계 170줄 가드 누락으로 유한값 노출 | **시험 없음** |
| 고불량률 (`d=1, r=0.98`) | `low=1, expected=2, high=1` | `expected > high` 불변식 위반 | `test_f6_parts_to_inspect_...` (`xfail(strict=True)`) |
| 최극단 (`d=10_000_000, r=1e-9`) | 2분 이상 미종료 | 연산 정지 위험 | **시험 없음** |
| 5% 외 목표 (`0.001`~`0.05`) | 정확한 `Needed` 반환 | `needed_defects`만 제공, 잔여 `K` 계산 함수 없음 | `test_the_gate_itself_opens_at_exactly_that_count` 통과 |
| 이미 놓친 불량 존재 (`m >= 1`) | G2 `C = field_count - misses` | `caught=0, missed=2`일 때 `0`(“비율 모름”) 반환 | `test_f6_g2_caught_...` (`xfail(strict=True)`) |
| 합격선 없는 모델 (`no_training_pass_cutoff`) | `field_count(no_pass_line()) == None` | `routing_forecast`·`report_cover.field_bar`는 여전히 `7개` 표시 | 기존 `xfail(strict=True)` 2건; `model_cover` `"현장 확인"` 행은 **시험 없음** |
| `routes._evidence_view` 통과 결과 | `field_count(view) == None` | **오표시**: 정상 모델도 `fieldConfig` 누락으로 `None` | `test_f8_field_count_...` (`xfail(strict=True)`) |
| `unverifiable_inputs` / `deletedReview` | `field_count(gate) == 0` | **오표시**: 불완전 집계를 유한 정수 `0`으로 반환 | **시험 없음** |

### 2.3 결정 (a)·(b)·(c)로 반드시 고쳐야 할 설계 문장 (항목 3)

| 결정 | 설계 위치 | 핵심 수정 사항 |
| --- | --- | --- |
| (a) 시험 사진 전용 | 1쪽 11줄, G6 336-348줄, G7 362·368-375줄 | `평가 사진`·`검증 사진`이 아닌 **선택에 쓰지 않은 `시험 사진` 불량 30장 이상**(기본 15% 분할 시 불량 약 200장 필요)으로 명시하고, 검증 사진만 있는 모델의 불가 안내 추가. |
| (b) 라인 자동 합격 미제공 | 1쪽 3-15줄, G1 90줄, G2 151-165줄, G3 207-209줄, G5 326줄, G6 346줄, G7 371·377줄, G8 405-407줄 | 자동 합격 적용 범위를 **폴더 검사와 실시간 검사**로 한정하고, 라인 판정은 허용 후에도 모든 합격 후보를 사람이 확인한다고 명시. |
| (c) 촬영 미입증 라인 기록 | G1 85-88·108-111줄, G3 209·217·226줄, G5 311-327줄, `inspector.md:18` | 촬영 미입증 라인 기록은 사람이 확인해도 `합격`이 되지 않으며, 대기 시 `waitingForReview`를 막을 수 있음을 안내. |

### 2.4 4가지 잘못된 유인 대 제품 방어 기제 (항목 4)

| 유인 | 제품이 막는 것 | 제품이 막지 못하는 것 |
| --- | --- | --- |
| 목표 완화 | `store.py:267`로 5% 상한 강제, `designation.py:1061`로 `minimumDefects < 30` 차단, `calibration.py:303`으로 합격선은 상향만 허용 | 1%→5% 완화를 사유 입력 없이 허용(`routes.py:573-574`, `auto-pass.md:133`) |
| 보지 않고 불합격 확정 | `inspection.py:2110`이 빠른 `OK`(<400ms) 차단, `P` 이중 확인(`ReviewMode.tsx`) | **빠른 `NG`는 무차단**(120ms 수락, `F` 단일 키), 기본 `secondCheckPercent=0%`, G5가 가짜 `NG`로 자동 합격 개방 및 `refresh_safety` 무력화 유발(F2) |
| 한 부품을 여러 개로 쪼개기 | 같은 SHA-256·같은 `partId`/폴더·같은 검사 내/라인 24시간 내 dHash 거리 ≤4 병합 | 다른 검사 회차 재업로드, 라인 24시간 초과, 임의 폴더/부품 번호, `담당자의 확인` 토글(F13) |
| 빠른 이름표 부착·삭제 | `sha256`·`groupKey` 동일 분할 배정, 학습 후 재표기는 기존 `frozenResults` 소급 불가, `secondCheckPercent > 0`일 때 2인 확인 | 기본 `secondCheckPercent=0%`, 이름표 지정 화면의 표시 시간 하한 없음, G4가 가리킨 경계 불량 사진의 양품 변경·삭제 후 재학습 차단 없음(F11) |

### 2.5 확정 불량 사진 1장의 `field_evidence.py` 전체 경로 및 탈락 지점 (항목 5)

| 단계 | 탈락·미집계 이유 | 코드 위치 | G1 명시 여부 |
| --- | --- | --- | --- |
| `assignments(N)` 진입 전 | 1. 비운영 검사(`trial`) | `inspection.py:631` | **누락** |
| 〃 | 2. `fieldConfig` 부재(합격선 없음·양품 이름표 변경·`patch`·학습형 화질 개선) | `inspection.py:1469-1479` | 합격선 없음만 언급 |
| 〃 | 3. 검사 중 지정·역할·기준 변경(`crossed`, `role_changed`, `rule_changed`+`NG`) | `inspection.py:745-755` | **누락** |
| 〃 | 4. 처리 실패·박스 한도 초과(`truncated`) `NG` 마감 | `field_evidence.py` 미배정 | **누락** |
| 〃 | 5. 합격선 상향·영역 변경으로 `key`가 바뀐 과거 확정 | `field_evidence.py:172` | **누락** |
| `confirmed` 필터 | 6. 이어받은 판정(`decisionSourceRun`·`carriedDecision`) | `field_evidence.py:615-620` | 86줄에 넣었으나 127줄 정의와 **모순** |
| `unified_bundles(M)` | 7. 동일 해시·동일 번호·시각 유사 병합(단, 미확정 `REJECTED_STREAM` 연결 불일치 존재) | `field_evidence.py:450-481, 591, 715-716` | 대체로 명시(다르게 연결되는 경우 **누락**) |
| `summarize(C)` | 8. `bundle["excluded"]`(학습·평가·이전 모델 근거 재사용·`rule_changed`·`dense` 점수 누락, 1장이 묶음 전체 오염) | `field_evidence.py:725, 730-731, 1049-1056` | 단일 사진만 언급(묶음 오염 **누락**) |
| 〃 | 9. `needsSecondCheck`(본인 및 뒤따르는 모든 묶음 대기) | `field_evidence.py:735-740` | 단일 건만 언급 |
| 〃 | 10. `driftHeld`·`driftReviewHeld`(놓친 불량만 집계) | `field_evidence.py:744-746, 804` | 명시 |
| 〃 | 11. `"unsampled" in streams`(1장이 묶음 전체 오염), 앞선 미확인 대기(`deletedReview` 포함), 재지정 중 `reentryEvidence` 분리 | `field_evidence.py:787, 807-810, 1001` | 묶음 오염·`deletedReview`·재지정 코호트 **누락** |

### 2.6 격식체 한국어·단위·조건·비보장 표현 (항목 6)

- 설계 문서의 안내 문장은 전반적으로 격식체(`합니다체`)를 잘 유지하고 있습니다.
- 수정이 필요한 항목은 F14에 정리한 (1) 현행 코드 기준 놓친 불량 단위(`건` → `부품 개`), (2) `목표 5%`의 대상 명시, (3) `평균 5개까지`의 비보장화, (4) `부품 대장`/`촬영 대장` 통일, (5) `97→127` 고정 숫자 매개변수화입니다.

---

## 3. 검증 결과 타당한 항목

- `sequential_gate.needed`와 `evidence_outlook.needed_defects`가 같은 함수를 호출해 목표 `0.1%~5%` 전 구간에서 `97·127·158` 및 `upper95` 경계가 정확히 일치합니다.
- `parts_to_inspect`의 불량률별(5%, 1%, 0.5%, 0.1%) 표와 G2 예시(`12/1,200, K=85` → `3,910~20,077`)가 모두 정확히 재현되었습니다.
- `Result.__post_init__`가 빈 `counts`나 `assumes` 생성을 막아, 조건 없는 수 객체 생성을 원천 차단하는 구조는 적절합니다.
- G4가 기존 `routing_forecast.forecast` 및 `report_cover.field_bar`의 검증 불량 오표시를 엄격한 예상 실패 시험 2건으로 정확히 고정해 둔 점은 훌륭합니다.
- G5에서 조사의 배수(2.1배·2.5배·14.8배)를 화면에 옮기지 않기로 한 판단과, G1에서 파일 해시를 폴더 이름으로 쓰던 실험 결과를 권고에서 제외한 판단은 타당합니다.
- G8에서 `목표 5%`와 “불량이 합격하지 않는다”의 차이를 `P(Binom(100, 0.05) >= 6) ≈ 38%`로 설명한 방향 자체는 정확합니다.
- `store.py:267`과 `designation.py:1061`이 5% 초과 목표 완화 및 30장 미만 하향 설정을 서버에서 차단하고, `calibration.py:303`이 합격선 하향을 막는 불변식은 견고합니다.

---

## 4. 검증하지 않은 항목 및 한계

- 작업 지시에 따라 정적 검토와 로컬 단일 프로세스 `pytest`만 수행했으며, **개발 서버(`mvr`)**, 전체 백엔드 시험(`scripts/rebuild/run_backend_tests.sh`), 웹 빌드, Playwright 브라우저 시험은 실행하지 않았습니다.
- 설계가 참조하는 미통합 브랜치(`ft-resultcounts-1`, `rc-drift-1`, `au-copy-1`, `ft-evalsheet-1`, `iv-burden-1`)와 결정 (a)·(b)·(c) 구현 브랜치는 체크아웃되어 있지 않아, 현재 작업 브랜치 HEAD(`a1691f4de`)와 과제에 적힌 결정 명세를 기준으로 검토했습니다.
- `비공개 데이터 A, B, C`의 원본 사진 및 서버 전용 산출물은 직접 열람하지 않았습니다.
- `evidence_outlook.py`의 `MOST = 10_000_000, RAREST = 1e-9` 조합은 2분 이상 미종료로 취소해 정확한 소요 시간을 측정하지 못했습니다.
