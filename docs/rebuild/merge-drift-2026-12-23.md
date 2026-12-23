# 변화 감지 브랜치에 합쳐진 줄기의 바탕을 합친 기록 (2026-12-23)

`8837ca0d5`(변화 감지 3차)에 `eb22b4286`(모든 출구에서 한 가지 판정)을 진짜 병합 커밋 `01a1101b5`로 합쳤다. 두 쪽이 함께 바꾼 파일은 31개이고 그중 13개가 충돌했다. 형제 브랜치는 합치지 않았다.

## 규칙

- **C1** 합격은 다른 기록으로 이어지지 않는다. **C2** 되돌리기는 합격을 살리지 않는다. **C3** 두 사람 확인은 끄거나 모든 합격에 적용한다. **C4** 두 번째 사람이 첫 판정을 모른다고 말하지 않는다. **C5** 합격의 확인과 내보내기는 잠금 안의 한 단계다.
- **V4** 불량으로 확인한 영역은 불량 의견이다. **V8** 보류는 `pass_stops.CONDITIONS`의 한 항목이다. **V12** 의견을 정리하는 합격에는 사진을 연 기록이 필요하다.

## 충돌한 파일

| 파일 | 고른 것 | 규칙 |
|---|---|---|
| `backend/api/v2/drift.py` | 줄기의 날짜별 집계에 내 거르기를 더했다. 증명되지 않은 라인 사진은 `verdicts.capture_unproven` 하나로 묻는다 | 하나의 판정 |
| `backend/api/v2/operations_status.py` | 사유 목록은 두 쪽의 합집합 | 없음 (더하기) |
| `backend/api/v2/operation_trends.py` | 놓침은 내 `missed_defect`, 증명되지 않은 사진의 양품은 판정이 아니라 의견. 채우기 번호는 큰 쪽인 9 | 엄격한 쪽 |
| `backend/api/v2/decision_records.py` | 줄기의 이력과 통보에, 접수할 때 읽은 변화 감지의 상태(`intake`)와 두 사람의 동의(`secondOpinions`)를 기록에 남긴다. 둘은 목록, 파일, 통보에 나가지 않는다 | C5, V8 |
| `backend/api/v2/field_reviews.py` | 내 의견 읽기를 없애고 카탈로그의 동의를 `opinions.agreements`로 기록에 옮긴다 | 의견은 `opinions.py`만 |
| `backend/api/v2/line_inference.py` | 두 쪽의 물음을 모두 묻는다. 재전송은 변화 감지(409)를 먼저, 줄기의 `automatic_pass_held`를 다음에 묻는다 | C5, 엄격한 쪽 |
| `backend/api/v2/inspection.py` | 두 복사 모두 줄기의 구조. 게시 직전에 프로젝트 잠금과 변화 감지의 잠금 안에서 한 번 더 묻는다. 내 거절(`_refuse_held_passes`)은 없앴고 보류된 합격은 사진마다 `재검` 폴더로 간다 | C5, V8 |
| `docs/manual/auto-pass.md` | 줄기의 문장(합격은 이어받지 않습니다) | C1 |
| `docs/manual/line-connection.md` | 두 쪽의 문장을 모두 둔다 | 없음 (더하기) |
| `docs/rebuild/api-v2.md` | 되돌리기는 줄기의 문장, 변화 감지의 사유는 내 문장 | C2 |
| `web/src/messages.operation.ts` | 두 쪽의 이름을 모두 둔다 | 없음 (더하기) |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts` | 줄기 쪽을 두고 스크립트로 다시 만들었다 | 만든 파일 |

충돌하지 않았지만 고친 파일:

| 파일 | 바꾼 것 | 규칙 |
|---|---|---|
| `backend/api/v2/pass_stops.py`, `copy_verdict.py` | 변화 감지의 조건은 `CONDITIONS`의 `change_watch` 하나다. 기록에 남긴 접수 때의 상태로 `drift_watch.closed_since_intake`를 묻는다. 접수 때의 상태가 없는 이전 기록은 재검(`pass_basis_unknown`)이다. 모델의 합격에만 묻는다 | V8 |
| `backend/api/v2/opinions.py`, `field_evidence.py` | 동의를 기록에서도 읽는다(`opinions.kept`). `field_evidence`에 따로 있던 의견 읽기를 없앴다 | 의견은 `opinions.py`만, V4 |
| `backend/api/v2/calibration.py` | `verdicts.capture_unproven`을 부른다 | 하나의 판정 |
| `backend/api/v2/pass_recall.py` | 이어받은 합격을 위한 갈래를 없앴다 | C1 |
| `backend/api/v2/drift_watch.py` | `ledger_schema`가 스스로 연 거래를 닫는다 | 예행 2 |
| `backend/api/v2/report_cover.py`, `report_tables.py`, `report_files.py`, `report_workbook.py` | 보류의 사유는 "보류 사유"로 적는다. 예외와 보류를 함께 적는 열은 "자동 합격 예외·보류 사유"다. 이 열 이름은 CSV에서도 바뀐다 | 화면 점검 S24 |
