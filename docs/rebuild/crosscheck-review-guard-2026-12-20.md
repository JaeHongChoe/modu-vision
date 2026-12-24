# 검토 화면 안전성 교차 검증 · 2026-12-20

**출하 판정에 사용하기에는 안전하지 않습니다. 배포를 보류하십시오.** 첫 불합격을 두 번째 사람이 일반 판정으로 덮으면 검사 결과 CSV에 합격이 찍힙니다. 라인에서는 이미 두 사람 확인 대상으로 정한 부품도 설정 변경과 되돌리기를 거치면 한 사람의 합격으로 끝납니다. 화면 밖 사진의 합격과 도우미의 400 ms 미만 승인도 재현했습니다.

검사 대상은 `22481cf10^1..22481cf10`과 `22481cf10..8a0a57bd9`입니다. 아래 위치는 제품 코드 `8a0a57bd9` 기준입니다. 두 범위를 합친 상태에서 확인했으므로 각 결함이 처음 발생한 커밋까지 특정하지는 않았습니다. 제품 코드는 변경하지 않았습니다.

## 중대 5건

| 번호 | 재현과 영향 | 근거 |
|---|---|---|
| B2 | 표본 비율 100%에서 첫 사람이 불합격을 확정하고 다른 검사 담당자가 두 사람 확인을 맡았습니다. 담당자가 현재 기록 번호 1과 `override=true`, `visibleMs=550`을 일반 판정 경로로 보내면 합격 1장, 의견 불일치 0장, 두 사람 확인 대기 1장이 됩니다. CSV의 현재 판정도 합격입니다. 정상적인 두 사람 확인 경로라면 재검으로 돌아갑니다. 대기가 사라지거나 장비에 출하 지시가 전달된 것까지 확인한 것은 아닙니다. | `backend/api/v2/inspection.py:2215-2231,2326-2332,2447-2450`, `backend/api/v2/review_queue.py:634,688-694` |
| B4 | 라인에서 불합격을 합격으로 번복해 두 번째 확인을 기다리게 했습니다. 같은 사람이 다시 합격을 보내면 409입니다. 담당자가 표본 비율을 100%에서 0%로 내린 뒤 첫 사람이 본인 판정을 되돌리고 다시 합격을 보내면 합격으로 끝납니다. 과거 선정 이력을 읽어도 비율이 0이면 대기를 생략합니다. 가림 설정은 계속 켜져 있습니다. | `backend/api/v2/line_inference.py:826-832,848-857,907-908`, `docs/manual/administrator.md:154` |
| D1 | 창을 680×300으로 줄이고 아래로 스크롤한 뒤 다음 사진으로 넘겼습니다. 사진이 보이는 영역 밖에 있는 상태로 700 ms 뒤 P를 누르면 해당 사진의 합격 기록이 표시됩니다. 탭의 표시 상태와 이미지 로드만 확인합니다. | `web/src/screens/inspection/useConfirmGate.ts:32-60`, `web/src/screens/inspection/ReviewMode.tsx:380-395,458-469,544-560`, `web/e2e/crosscheck-review-guard.spec.ts:45-76` |
| D2 | 도우미의 실제 불합격 → 합격 승인 카드에서 확인란을 선택하고 승인할 때 이미지 요청 시작부터 승인 콜백까지 약 100 ms였습니다. 실제 노출 시간은 이보다 짧습니다. 이미지 로드 직후부터 승인할 수 있습니다. 합성 승인 요청으로 화면과 콜백을 시험했고 실제 도우미의 최종 쓰기는 실행하지 않았습니다. 시간 없는 요청을 받아 주는 서버 호환 규칙은 결함으로 세지 않았습니다. | `web/src/assistant/DecisionCheck.tsx:70-74,129-136`, `web/src/assistant/RunTimeline.tsx:620-625,690-696,708-713`, `web/e2e/crosscheck-review-guard.spec.ts:4-43` |
| R1 | 모델이 양품으로 예측한 불량을 결과 화면에서 양품으로 바꿀 때 빈 사유는 막습니다. 작성한 사유는 HTTP 요청에서 빠집니다. 합성 평가 오답을 둔 프로젝트에서 사유 없는 개별 변경과 일괄 이동이 성공했습니다. 도우미도 사유 없는 변경을 미리 보여 주며 같은 요청으로 변경됩니다. 직접 `reason`을 넣으면 422입니다. 이후 학습 자료에서 해당 불량이 빠질 수 있습니다. 과거에 고정한 평가 결과가 삭제된다는 의미는 아닙니다. | `web/src/screens/result/RelabelGoodDialog.tsx:38-58`, `web/src/api/hooks.ts:720-721`, `web/src/api/http/index.ts:1541-1550`, `backend/api/v2/routes.py:109-119,1364-1386,1462-1483`, `backend/assistant/photo_edits.py:181-187,198-203,273-288` |

## 경미 7건

가림 실패의 경우 첫 의견을 알 수 있음을 확인했습니다. 노출만으로 확정 판정까지 바뀌는 사례는 B2와 분리했습니다.

| 번호 | 재현과 영향 | 근거 |
|---|---|---|
| B1 | 기본 대기열과 전용 화면 배지는 첫 판정을 가립니다. 같은 검사 담당자에게 전용 화면이 받는 사진 응답과 대기 목록 응답은 첫 불합격을 보냅니다. 한 장짜리 검사에서는 집계와 현재 판정 필터로도 알 수 있습니다. 검사 CSV, 결정 기록과 CSV, 도우미 미리 보기의 이전 판정에도 남습니다. 결과 화면의 대기 표는 첫 판정 배지를 직접 그립니다. | `backend/api/v2/review_queue.py:523-533`, `backend/api/v2/inspection.py:1628,1776-1783,1792-1804,1853-1857,2447-2450`, `backend/api/v2/decision_records.py:725-745`, `backend/assistant/decision_preview.py:211-229`, `web/src/screens/access/ProjectRoute.tsx:517-523,681-709`, `web/src/screens/inspection/SecondCheckNotice.tsx:165-181` |
| B3 | 라인 재검 목록에 뜬 대기 건을 같은 검사 담당자가 결정 기록에서 조회하면 첫 합격과 부품 직접 확인 메모를 읽을 수 있습니다. 목록은 이전 사유를 쓰지만 기록 이력은 그대로 보냅니다. | `backend/api/v2/review_queue.py:160-170`, `backend/api/v2/line_inference.py:833-834,855-857,918`, `backend/api/v2/decision_records.py:702-709,725-731` |
| P1 | 프로젝트 검사 담당자의 속도 조회는 403이지만 결정 기록의 판정 변경 이력에 첫 사람과 표시 시간 617 ms가 함께 나옵니다. 개별 속도와 일부 집계를 복원할 수 있습니다. 다른 프로젝트의 접근 차단을 우회하지는 않았습니다. | `backend/api/v2/access.py:176-183,585-588`, `backend/api/v2/decision_records.py:312-318,725-731,937-944` |
| P2 | 시스템 작업 표시와 같은 문자열을 로그인 이름으로 등록할 수 있습니다. 이 계정의 120 ms 불합격이 담당자 집계에서 통째로 빠집니다. | `backend/api/v2/decision_records.py:892-906`, `backend/tests/test_crosscheck_review_guard_2026_12_20.py:150-160` |
| D3 | 표시 시간을 먼저 반올림하므로 내부 시계가 399.75 ms일 때 P를 받아 400 ms로 보냅니다. 두 차례 화면 갱신 뒤부터 재므로 이 경계 시험만으로 실제 화면 노출이 400 ms보다 짧았다고 단정할 수 없습니다. | `web/src/screens/inspection/confirmGate.ts:70-74`, `web/src/screens/inspection/useConfirmGate.ts:43-47` |
| D4 | 단추를 누른 뒤 사진을 숨겼다가 같은 번호와 기록 번호로 다시 보이면 이전 입력을 여전히 유효하다고 판단합니다. 내부 입력 검사에서 재현했습니다. 브라우저의 단추 비활성화까지 넘어 저장된 사례는 확인하지 못했습니다. | `web/src/screens/inspection/confirmGate.ts:61-63,106-107`, `web/src/screens/inspection/useConfirmGate.ts:29-34,52-57,124-141` |
| T1 | 현장이 한국이고 브라우저가 UTC이면 검사 결과 다운로드의 `timeZone=UTC`가 현장 설정보다 먼저 적용되어 제목도 UTC가 됩니다. 라인 부품 접수 시각도 브라우저 시계로 표시합니다. 열 제목과 값은 서로 일치합니다. 기존 시험은 요청자의 시간대 우선을 명시하므로 현장 시간대 고정 요구와 충돌합니다. 어느 기준을 적용할지 결정이 필요합니다. | `web/src/api/http/index.ts:1787`, `web/src/screens/inspection/LineReview.tsx:272`, `web/src/domain/format.ts:86-96`, `backend/api/v2/display_names.py:51-58,79-83`, `backend/api/v2/inspection.py:2352,2390,2457`, `backend/tests/test_display_zone_2026_12_19.py:37-42` |

## 보호되는 범위와 한계

- **서버 판정**. 합격 399 ms는 422, 400 ms는 허용합니다. 빠른 불합격과 시간 없는 판정을 받고, 후자는 미측정으로 셉니다. 일반·라인·두 번째 판정의 서버 검사는 각각 `backend/api/v2/inspection.py:2064-2067,2229-2231`, `line_inference.py:896-898`, `review_queue.py:628-641`에 있습니다. 임의 클라이언트가 긴 시간을 제출하거나 값을 생략할 수 있습니다. 서버는 실제 표시 시간을 증명할 수 없습니다. 이 한계는 결함 수에서 제외했습니다.
- **입력과 사진**. 폴더 검사에서 빠른 연속 P, F 반복, 두 번 클릭, Enter를 누른 채 다음 사진으로 이동하고 다른 탭을 연 뒤의 반복 입력을 확인했습니다. 다른 사진이나 오래된 기록 번호로 확정이 넘어가는 현상은 재현되지 않았습니다. 별도 탭은 입력 반복 시험에 썼습니다. 두 명의 동시 쓰기는 서버 요청 경합으로 검사했습니다. 일반 사진 일괄 합격 경로는 검토한 판정 API와 화면에서 찾지 못했습니다. 일괄 이름표 변경은 R1에 해당합니다. 라인 화면은 `web/src/screens/inspection/LineReview.tsx:118-151,155-175`의 공통 보호와 서버 요청을 확인했습니다. 실제 장비에서 조작하지 않았습니다.
- **가림과 설정**. 기본 가림은 켜짐, 기본 표본 비율은 0%입니다. 선별 검사는 설명서에 명시된 예외입니다. 프로젝트 담당자와 관리자가 설정을 변경할 수 있으며 변경 전후 값이 접근 이력에 남습니다. 검사 담당자의 변경은 403입니다. 이미 맡은 건도 가림을 끄고 다시 읽으면 첫 판정이 보입니다. 다시 켜면 응답에서 빠지고 옛 화면의 동의 요청은 409입니다. 이미 받은 판정은 화면 이동 상태에 남을 수 있습니다. `web/src/screens/access/ProjectRoute.tsx:680-709`는 이동 때 전달한 배정 내용을 사용합니다. 브라우저 뒤로 가기로의 노출은 별도로 실증하지 않았습니다. 첫 사람의 자기 확인은 목록과 서버에서 차단됩니다. 다른 사람 판정에 대한 되돌리기는 기존 규칙대로 의견 불일치로 분류합니다. 근거는 `backend/api/v2/review_queue.py:263-271,562-574,636-637,670-675`와 `inspection.py:2161-2169`입니다.
- **검토 속도**. 세 판정 중 400 ms 합격과 120 ms 불합격은 1초 미만 2건, 나머지는 미측정 1건입니다. 라인 두 번째 사람의 2,500 ms 반대 의견도 1건으로 셉니다. 속도 조회는 검사 담당자 403, 접근 불가 프로젝트 404입니다. 원시 이력 공개와 특정 사용자 누락은 P1·P2에 해당합니다.
- **백업**. 서버와 백업이 같은 설치 폴더의 배타 잠금을 사용합니다. 쓰기 측 선점과 백업 측 선점을 바꿔가며 동시 진입을 거절하고 해제 후 재진입하는지 검사했습니다. 종료 도중 잠금 대기와 시간 초과도 시험했습니다. 실행 중인 서비스의 데이터를 직접 백업하지 않았습니다. 근거는 `backend/team_server.py:673`, `backend/team_restore.py:63-101,1371-1375`입니다.
- **일자와 주차**. UTC 일요일 23:59와 월요일 00:01은 한국에서 같은 월요일 08:59와 09:01입니다. 한국 일요일 23:59만 앞 주에 들어갑니다. 동일한 원본에서 현장 설정을 한국에서 UTC로 바꿨을 때 결정 기록 CSV의 시각·모델 생성 시각 열 제목과 시각 값이 함께 바뀌었습니다. 요청에 시간대가 없을 때의 결과입니다. 근거는 `backend/api/v2/operation_time.py:9-19`, `decision_records.py:740-756`, `web/src/domain/trends.ts:53-68`입니다.

## 검사를 없애도 통과할 시험

다음은 시험의 입력과 단언을 대조한 결과입니다. 제품 코드를 변형해서 실행하지 않았습니다.

- `backend/tests/test_review_confirm_binding_2026_12_19.py::test_a_confirmation_lands_only_on_the_addressed_photo`와 `::test_a_confirmation_for_a_revision_no_longer_shown_is_refused`는 표시 시간을 보내지 않습니다. 서버의 400 ms 거절을 삭제해도 사진 번호와 기록 번호 검사는 통과합니다.
- `web/e2e/second-check.spec.ts:51,99`는 `web/e2e/confirm.ts:8-11`에서 입력 가능한 상태를 기다립니다. 대기 시간을 0으로 줄여도 400 ms 미만 입력을 시험하지 않습니다. 첫 번째 시험은 화면 배지와 선택지를 검사하지만 실제 서버의 응답은 검사하지 않습니다.
- `backend/tests/test_review_claims.py::test_pending_second_checks_sample_current_confirmations_without_loading_photos`는 배정 수와 상태만 검사합니다. `web/e2e/project-access.spec.ts:65`는 모의 서버에서 설정과 검토 속도를 검사합니다. 실제 서버의 첫 판정 가림을 빼도 두 시험은 감지하지 못합니다.
- `backend/tests/test_review_pace_2026_12_20.py:176`은 대기열 가림과 빠른 두 번째 합격 거절을 직접 검사합니다. B1의 별도 조회 경로는 검사하지 않습니다. `web/e2e/relabel-good.spec.ts:6`도 대화상자는 확인하지만 HTTP에 사유가 담기는지는 확인하지 않습니다.

## 개발 서버 시험 기록

시험 커밋은 `1bc37e0413d7404b213b597534234f548d83160e`입니다. 이후 변경은 이 보고서뿐입니다. 모의 추론과 합성 사진을 사용했습니다. 아래 예상 실패는 재현한 결함입니다. 예상과 달리 통과하면 해당 시험이 실패합니다. 백엔드는 지정한 안전성 단언에서 발생한 예외만 예상 실패로 인정합니다.

| 범위 | 통과 | 예상 실패 | 건너뜀 | 예상 밖 실패 |
|---|---:|---:|---:|---:|
| `backend/tests/test_crosscheck_review_guard_2026_12_20.py` | 4 | 18 | 0 | 0 |
| `backend/tests/test_review_pace_2026_12_20.py` | 6 | 0 | 0 | 0 |
| `backend/tests/test_review_claims.py` | 10 | 0 | 0 | 0 |
| 추가 백엔드 시험 | 16 | 0 | 0 | 0 |
| `web/e2e/second-check.spec.ts` | 2 | 0 | 0 | 0 |
| `web/e2e/project-access.spec.ts` | 17 | 0 | 0 | 0 |
| `web/e2e/review-dwell.spec.ts`, `web/e2e/relabel-good.spec.ts` | 4 | 0 | 0 | 0 |
| `web/e2e/crosscheck-review-guard.spec.ts` | 1 | 2 | 0 | 0 |
| Vitest의 `confirmGate`, `trends`, `crosscheckReviewGuard` | 19 | 3 | 0 | 0 |

Playwright의 25건 성공 표시는 예상 실패 2건을 포함합니다. 추가 백엔드는 백업 잠금 4건, 사진·기록 번호 3건, 시간대 3건, 한국 날짜 경계 1건, 도우미 승인 경합 4건, 오래된 판정과 동시 쓰기 1건입니다. 웹 빌드와 새 웹 파일 세 개의 서식 및 정적 검사를 실행했습니다. 전체 회귀 시험, 별도 팀 서버 브라우저 시험, 실물·실장비 시험은 실행하지 않았습니다.

### 재현 시험 식별자

아래 백엔드 시험은 모두 `backend/tests/test_crosscheck_review_guard_2026_12_20.py`에 있습니다.

```text
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[claimed]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[pending]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[counts]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[filter]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[csv]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[ledger]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[export]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_reviewer_cannot_read_first_verdict[assistant]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_second_pass_must_dispute_the_first_reject
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_review_time_is_not_public_in_history
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_named_reviewer_is_still_counted
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_line_pending_pass_does_not_reveal_first_opinion
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_selected_line_stays_selected_after_ratio_change
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_missed_defect_requires_a_durable_reason[patch]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_missed_defect_requires_a_durable_reason[bulk]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_missed_defect_requires_a_durable_reason[reason]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_missed_defect_requires_a_durable_reason[assistant]
backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_csv_from_remote_browser_keeps_site_zone
```

웹에서 예상 실패로 재현한 시험은 다음과 같습니다.

- 도우미가 불합격을 합격으로 바꿀 때에도 사진을 400 ms 확인한다
- 사진을 화면 밖에 둔 채 다음 장으로 넘긴 경우 합격 키를 받지 않는다
- 400 ms가 되기 전에는 반올림으로 합격 키를 받지 않는다
- 사진이 가려졌다 다시 나타나면 앞서 누른 단추의 입력을 버린다
- 놓친 불량을 양품으로 바꿀 때 적은 사유를 변경 요청에 담는다

시험 작성 중 앞의 두 브라우저 시험은 각각 이미지 시각을 얻지 못하거나 처리 불가 사진을 선택해 실패했습니다. `backend/tests/test_crosscheck_review_guard_2026_12_20.py::test_missed_defect_requires_a_durable_reason[assistant]`도 처음에는 시험용 사용자 정보가 없어 실패했습니다. 시험 조건을 수정한 후 위와 같이 재현했습니다.

### 정리

이 작업에서 실행한 pytest, Vitest, TypeScript, Vite 빌드·미리 보기, Playwright·Chromium, ESLint, Prettier는 모두 종료됐습니다. 작업 폴더와 임시 폴더 기준으로 남은 프로세스는 점검용 셸을 제외하고 0개였으며 미리 보기 포트의 대기 소켓도 0개였습니다. `mvr --drop`으로 이 작업의 개발 서버 체크아웃과 임시 폴더만 삭제했습니다.
