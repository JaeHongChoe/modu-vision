# 판정 기록이 백만 건일 때 사진 목록과 운영 추이, 모델 복귀

## 개발 서버에서 잰 시간

단위는 초다. 수정 전은 [12월 28일 측정](measured-at-scale-2026-12-28.md)의 첫 요청이다. 당시 10만 건 부하는 사진 목록 8.96, 복귀와 재전송 4.16, 나머지 4.05였다. 백만 건 부하는 약 5였다. 수정 후에는 세 번 중 가장 오래 걸린 시간을 썼다. 부하는 개발 서버의 직전 1분 평균이다. 실제 사진 전송과 사람 판정, 조회는 팀 서버 시험 클라이언트를 썼다. 모델 추론은 시험용 응답이며 네트워크와 브라우저 시간은 빠진다.

| 기다리는 요청 | 10만 건 전 | 후 | 부하 | 100만 건 전 | 후 | 부하 | 기준 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 확정한 라인 사진 20장 | 0.6213 | 0.0266 | 9.37 | 6.3 | 0.0187 | 7.67 | 1 |
| 90일 판정 추이 | 0.6583 | 0.0242 | 9.57 | 6.5 | 0.0258 | 6.88 | 2 |
| 모델 복귀 후 첫 사람 판정 | 6.7990 | 0.0525 | 9.26 | 76.2 | 0.0801 | 7.53 | 2 |
| 모델 복귀 후 첫 라인 사진 | 6.7072 | 0.2243 | 9.32 | 86.2 | 0.3066 | 7.33 | 1 |
| 운영 모델 재지정 9회 | 미측정 | 0.0979 | 9.32 | 미측정 | 0.1087 | 7.33 | 2 |
| 복귀 후 사람 판정과 동시에 보낸 라인 사진 | 미측정 | 0.2984 | 9.32 | 미측정 | 0.4220 | 7.33 | 1 |
| 같은 요청 키로 재전송 | 0.0387 | 0.0541 | 9.62 | 0.02 | 0.0792 | 7.14 | 1 |
| 첫 화면 | 0.0603 | 0.1240 | 9.62 | 미측정 | 0.1093 | 7.13 | 2 |
| 운영 상태 | 0.0170 | 0.0170 | 9.57 | 0.02 | 0.0218 | 7.13 | 2 |
| 2만 장 검사 보고서 | 3.4496 | 3.2845 | 9.59 | 미측정 | 3.2687 | 6.02 | 2 |

재현 명령은 `python -m backend.tests.bench_scale_requests <새 폴더> 2 4 6 7 --records 1000000`이다. 10만 건은 마지막 수를 100000으로 바꾼다. 개발 서버에서 mvr로 실행했다. 측정은 시험 대기열 밖에서 한 번에 한 프로세스로 진행했다. 자료 생성 시작 부하는 각각 10.45와 8.17이었다.

원본 측정 파일은 그대로 가져왔다. 현재 버전에서는 원본의 과거 자동 합격 표본을 만들 때 평가 자료 구분이 없어 재검이 되었다. 또 원본 4번은 첫 요청이 전체 집계를 다시 만들 때만 성공한다. 별도 실행 파일에서 그 시험용 평가에만 `split="test"`를 보충하고 전체 집계를 부르면 실패하도록 바꿨다. 과거 60일 기록 중 절반이 운영 모델의 기록이다. 매번 다른 모델을 지정한 상태로 준비한 후 실제 지정 API로 복귀시켰다. 사람 판정, 사진 전송, 둘을 동시에 보낸 경우를 각각 세 번씩 재서 매번 첫 요청을 확인했다. 이 모델은 실제 학습 자료가 없어 드리프트 기준 자료를 만드는 시간은 확인하지 못했다. 동시 전송은 세 번의 관측으로, 어떤 부하에서도 지연이 없다는 보장은 아니다.

## 복귀 직후의 진행 조회와 색인 갱신

운영 모델을 다시 지정한 뒤 판정을 한 건도 더 쓰지 않고 `GET /models/model/routing-forecast`를 한 번 호출했다. 개발 서버 mvr에서 백만 건 중 해당 모델 50만 건, 지정 0.0412초, 진행 조회 0.0393초였다. 조회 기준은 2초다. 자료 생성 시작 부하는 11.14, 조회 때 부하는 5.35였다. 시험 대기열 밖에서 측정 프로세스 하나를 실행했다.

재현 명령은 `python -m backend.tests.bench_scale_requests <새 폴더> 4 --progress --records 1000000`이다. 위와 같은 시험 모델에는 저장된 평가가 없어 평가 사진은 빈 목록으로, 기준은 자료를 만들 때와 같은 값으로 제공했다. 실제 지정, 현장 근거 조회와 진행 계산을 거쳤고, 원문 전체 계산을 부르면 실패하게 했다. 응답에서 이 규칙의 기록이 있고 복귀 후 새로 확정한 부품은 0개임을 확인했다. 이 시험 규칙에는 양품 이름이 없어 분류 모델의 별도 현장 표본 비교(`calibration.confirmed_rows`) 시간은 포함하지 않는다.

* **복귀 직후 진행 수치**. `field_tally.confirmed_parts`는 마지막 판정 때의 복귀 시각과 지금 묻는 시각이 달라도 단위별 첫 수신 시각을 쓴다. 수신 전, 수신 사이, 수신과 같은 시각, 마지막 수신 후, 복귀 시각을 없앤 경우를 차례로 물었다. 판정을 다시 쓰지 않고도 원문 계산과 같은 3, 2, 2, 0, 3개였다.
* **합격을 보류하는 규칙이 달라질 때**. `operation_trends.LOOKUP_REVISION`을 올리면 `trend_lookup_fill`에서 이전 번호의 완료 표시를 지우고 백그라운드에서 처음부터 채운다. 이전 버전으로 되돌릴 때도 같은 절차를 거친다. 완료 전에는 두 조회 모두 기존 방식으로 읽는다. 과거 버전의 라인 기록마다 `pass_held`의 답과 사유를 구해 둔 값과 대조한다. 시험에서 합격 한 건의 규칙을 바꿔, 채우기 전과 도중, 중단하고 다시 시작해 끝낸 뒤 모두 보류로 나오는지도 확인했다.
* **원문만 바뀐 기록**. 일반 저장 절차를 거치지 않은 변경은 두 조회가 즉시 원문에서 확인한다. 시작 작업이 이미 끝난 뒤 생긴 변경도 다음 시작 때는 `dirty=1` 색인에서 한 번에 최대 2천 건씩 꺼내 갱신한다. 각 기록을 처리하는 트랜잭션 안에서만 표시를 지운다. 시험에서는 바뀐 401건을 한 번에 97건씩 처리했다. 매번 남은 번호가 맞고 사진별 부품 번호와 합격 보류 목록이 전체 조회와 같았으며, 마지막에는 표시가 하나도 남지 않았다.

### 실행 중 새로 들어온 프로젝트

서버를 다시 시작할 필요가 없다. 새 경로의 프로젝트에 처음 접근하면 시작 확인 전용 요청을 제외하고 `access.py:97`에서 `carried.compare`를 부른다. 비교 작업은 `carried.py:2401`에서 `ensure(project, announce=True)`를 실행한다. 원장이 있으면 `carried.py:2510–2512`에서 쓰기 트랜잭션을 열고 `field_evidence.finish`를 부른다. 여기서 집계와 함께 `unit_receipts`를 남긴 뒤(`field_evidence.py:1370`) 프로젝트를 비교 완료로 표시한다(`carried.py:2532`). 대조가 끝나지 않았으면 `routes.py:183`의 `require_ready`가 진행 상황과 함께 503을 돌려준다. 이 경로는 코드로 확인했다.

## 무엇을 바꿨나

* **복귀 시점과 무관하게 유지하는 집계**. 같은 묶음, 연결된 묶음, 같은 사진 또는 같은 부품 번호로 이어진 기록은 한 단위다. 점수에 들어가지 않는 기록도 이 연결에 참여한다. 그래서 모든 기록의 수신 시각을 남기고 단위마다 가장 이른 시각을 기존 색인의 `old` 자리에 둔다. 한 장이 빠져 단위가 갈라지면 남은 기록끼리 다시 연결한다. 복귀 시각과 같거나 그 뒤에 처음 온 단위만 새 근거로 삼는다. 확인 대기 앞까지만 유리한 결과를 인정하고 놓친 불량은 즉시 센다. 일반 집계와 복귀 집계가 같은 단위를 쓴다.
* **이전 원장의 집계**. 예전 `old` 값은 참과 거짓이었다. 합계에 `receipts` 표시가 있어야 수신 시각으로 해석한다. 시작 시 기존 `carried.start_check → field_evidence.finish` 작업이 원장 전체를 읽고 합계와 대조한다. 완료 표시는 같은 트랜잭션에서 남긴다. 중단되면 이번 변경은 전부 취소되고 다음 시작 때 다시 대조한다. 이 작업 중에는 기존 시작 확인 절차가 프로젝트 사용을 막는다. 이전 원장을 직접 읽는 경우에도 완성 전에는 기존 전체 계산을 쓴다. 일부만 센 숫자로 합격을 허용하는 경로는 없다. 최초 시작의 전체 대조 비용은 남는다.
* **확정한 사진 목록**. 개발 서버에서 실행 계획을 보면 첫 쪽과 다음 두 쪽 모두 `SCAN mes.decisions USING INDEX decided_line_page`였다. 정렬과 사람의 판정을 확인하는 필터는 그대로다. 실제로 뒤에서 `_sent_parts`가 원본 사진 색인에 없는 원장을 끝까지 읽었다. 원본 파일이 없는 측정 자료에서는 매번 첫 행부터 읽었다. 이제 이 목록에 한해 원장 안에서 사진 해시로 후보를 찾고 실제 내용을 다시 확인한다.
* **운영 추이**. 15분 합계에서 빼야 하는 사람의 합격을 찾으려고 `_waiting_passes`가 기간 안의 사실 표와 합격 기록을 다시 읽었다. 라인 합격은 그 기록 자체로 유효성을 알 수 있어 쓸 때 확인한다. 합격이 보류됐거나 검사 설정에 따라 달라질 수 있는 건만 시간 색인으로 찾아 기존 조건을 다시 적용한다. 지운 검사의 별도 집계는 검사 번호 범위를 쓴다.
* **사진과 추이 색인**. `trend_lookup`과 `trend_lookup_fill`은 원장에서 다시 만들 수 있다. 외부 수정은 트리거가 표시해 두 조회 모두 원문도 확인한다. 이전 원장은 `operation_trends._fill_step`에서 최대 2천 건씩 처리한다. 중단되면 마지막으로 커밋한 행 다음부터 잇는다. 그 전에는 예전 조회를 쓴다. 별도 사용자 설정이나 복귀 때 복원할 권한 정보는 추가하지 않았다.

## 전체 원장을 읽을 수 있는 곳

`git grep`으로 백엔드의 `mes.decisions`, `trend_facts`와 원장을 직접 연 `from decisions`를 찾아 호출 경로와 조건을 확인했다. 아래에서 ‘범위’는 색인으로 대상을 줄인다는 뜻이다. 해당 범위 자체가 클 때 시간은 늘 수 있다. ‘전체’는 결과가 한 건이어도 후보가 없으면 끝까지 읽을 수 있는 경우를 포함한다.

| 위치 | 기다리는 사람 또는 작업 | 읽는 범위와 남은 이유 |
|---|---|---|
| field_tally.change, field_evidence.refresh | 라인과 사람 판정 | 변경 단위와 집계 색인. 복귀 시 원문 전체 읽기를 없앴다. |
| field_evidence._records, finish, recount_withdrawals, field_reviews._rebuild | 시작·복원, 여러 판정을 한꺼번에 철회하거나 두 사람 설정을 바꾸는 작업 | 시작은 전체, 일괄 변경은 해당 규칙 전체. 대상이 한 장으로 확정되는 철회는 그 단위만 읽는다. |
| field_evidence._matching_bundles, assign, stop_notice, _deleted_review, calibration._reject_counts | 새 사진, 중지 사유와 지운 검사 확인 | 규칙·그룹·해시·표본·모델 색인. 라인 사진의 유사도 비교는 같은 규칙과 입력 경로 후보에 24시간 조건을 적용한다. 후보와 연결 수에 비례한다. |
| field_learning.decided_line_photos, _sent_parts | 사진 목록, 학습 후보 등록 | 목록은 페이지와 해시 색인. 등록과 고정 평가 편입은 전체. 손상된 다른 기록에 같은 사진이 있는지도 확인해야 한다. |
| operation_trends._waiting_passes, hold_comparison, _deleted_reviews, _deleted_photos | 추이 조회 | 15분 합계와 확인 대상, 모델별 놓침 색인, 삭제 검사 번호 범위. 같은 기간에 사람이 합격시킨 폴더 사진이 많으면 설정 확인 비용이 남는다. |
| pass_progress.confirmed_parts | 자동 합격 진행 조회 | 수신 시각 집계가 준비되면 단위 색인과 첫 기록 한 건. 집계가 없거나 첫 기록의 배정 시각을 읽을 수 없으면 규칙 전체. |
| operation_trends.prepare, _fill_lookup | 기존 색인 준비와 시작 작업 | 행 번호 또는 변경 표시 색인으로 분할. 새 조회 색인은 백그라운드에서만 과거 자료를 채운다. |
| operation_trends.search_decisions, decision_records.decisions | 판정 검색·내보내기 | 시간·이름·부품 번호 색인과 페이지 제한. 이름 중간 문자열, 사유와 종류 등 드문 조건은 전체 후보를 볼 수 있다. |
| decision_records.decision_summary, drift.summarize, drift_watch | 기간 집계·변화 감시 | 시간 범위. 기간 내 기록을 각각 읽어야 하는 지표가 있다. |
| decision_records.review_pace_counts, require_unmasked_document | 검토 속도와 보고서 접근 확인 | 전체. 날짜를 알 수 없는 손상 기록과 가림 대상도 확인한다. |
| review_queue, second_check_raise.single_passes, carried.single_line_passes | 검토 목록과 두 사람 설정 변경 | 전체. 검토 목록과 두 사람 확인은 다른 작업 범위다. |
| field_evidence.change_target, prior_field_inputs, calibration.confirmed_rows, evaluation_records._pages | 기준 변경, 학습 준비와 평가 | 전체 또는 끝까지 페이지 순회. 과거 연결과 판정 철회를 보존해야 한다. |
| notice_follow._create, _open, expected | 업그레이드와 통보 대상 변경 | 과거 통보 대상 수집과 모델별 전체 비교. 개별 통보는 번호로 조회한다. |
| carried.index_gaps, _relines, unadopted, unlinked, unlinked_rejects, record_recovery.set_aside | 시작·복구, 미연결 불합격 확인 | 누락·손상은 전체 대조가 남는다. 반복 기록은 부분 색인, 검사별 복구는 번호 범위다. |
| project_removal._open_work, _read, line_originals._walk, _find_all, decisions_of | 프로젝트 삭제, 사진 보관·정리 | 전체 또는 행 번호로 분할해 끝까지 확인. 삭제 전 증거가 빠지지 않아야 한다. |
| access, review_claims, inspection, inspection_evidence, report_tables, line_inference, line_answers, live_copies, restored_passes, explanation_access | 개별 권한·사진·검사 확인, 사본·보고서 | 번호·검사 범위·보류 색인 또는 다른 표의 대상별 조회. 원장 전체가 아닌 개별 검사와 사본 수에 비례한다. |

첫 검토 목록과 두 사람 확인 코드는 건드리지 않았다. 7번에 포함된 2만 장 보고서 발급은 별도 작업이다. 자동 합격을 열 때 쓰는 자료나 삭제 근거까지 목록용 색인만 믿도록 바꾸지 않았다.

## 대조와 검증

개발 서버에서 `test_scale_requests_2026_12_29.py`의 세 시험이 통과했다. `earlier_records`에 있는 이전 버전 자료 16개 파일을 함께 넣었다. 집계는 기존 `test_field_tally_2026_12_24.py`의 생성기로 만든 3,100건을 섞어 넣고 수신 경계, 복귀 취소, 묶음 연결과 분리, 철회 후의 값을 원문 전체 계산과 비교했다. 사진과 추이는 라인과 지운 검사, 시험 기록, 서명 손상이 섞인 3,200건에서 색인 채우기를 중단하고 다시 열었다. 부품 번호와 세 쪽의 순서, 대기 중인 합격의 판정 번호 및 지운 검사 수를 비교했다.

개발 서버 작업 사본에서만 아래 세 곳을 동시에 틀리게 바꿔 세 시험이 모두 실패하는 것을 확인했다. 이후 커밋한 코드로 되돌렸다.

* `backend/tests/test_scale_requests_2026_12_29.py::test_receipts_survive_a_return_split_and_withdrawal`에서 복귀 시각 이상을 미만으로 뒤집었다. 경계 7.25에서 놓친 불량이 401건에서 258건으로 바뀌었다.
* `backend/tests/test_scale_requests_2026_12_29.py::test_line_parts_and_page_match_unindexed_ledger`에서 색인 갱신 전의 수정 기록을 빼자 사진을 바꾼 부품의 번호가 사라졌다.
* `backend/tests/test_scale_requests_2026_12_29.py::test_pending_and_deleted_match_all_pass_bodies`에서 같은 조건을 추이에서 빼자 서명이 사라진 합격이 대기 목록에서 빠졌다.

이 측정은 개발 도중에 진행했다. 이후 이전 원장과 일부 표가 없는 원장을 확인하는 조건을 보강하고 중단 시 되돌리기 시험을 추가했다. 화면과 응답 형식은 바꾸지 않았다. 전체 백엔드 시험은 통합할 때 실행하므로 여기서는 실행하지 않았다.

기존 `backend/tests/test_field_evidence.py::test_repeated_pending_photos_do_not_recount_the_whole_inspection`은 복귀 시 전체 집계를 **해야** 통과하도록 되어 있었다. 개발 서버 mvr 첫 실행에서 153건 통과, 이 한 건 실패였다. `-p no:mv_free_apps`로 해당 시험만 다시 실행해도 같은 단언에서 실패했다. 원문 전체와의 수치 비교를 유지하고 복귀 시각이 바뀌었으며 전체 집계가 없었는지 검사하도록 수정했다. 수정 후 이전 버전 기록 시험과 함께 154건이 통과했다.

### 추가 수정 후 재실행한 파일

개발 서버 mvr에서 `27ef50277`의 아래 8개 파일을 다시 실행했다. 431건 통과, 건너뜀과 실패 각각 0건이다. 아래 파일명은 모두 `backend/tests/` 기준이다.

* 169건 통과. `test_scale_requests_2026_12_29.py`, `test_field_tally_2026_12_24.py`.
* 78건 통과. `test_field_evidence.py`, `test_pass_progress.py`.
* 81건 통과. `test_v2_operation_trends.py`, `test_v2_field_learning.py`.
* 103건 통과. `test_index_fill_2026_12_27.py`, `test_upgrade_changes_2026_12_23.py`.

개발 서버 작업 사본에서 네 가지 잘못을 일부러 넣고 mvr에서 새 시험 네 건만 실행해 모두 실패하는 것을 확인했다. 아래는 각각 실패한 시험과 그 이유다.

* `backend/tests/test_scale_requests_2026_12_29.py::test_progress_after_return_before_any_new_decision`에서 복귀 날짜가 있으면 집계를 쓰지 않도록 하자 3개 대신 답이 없었다.
* `backend/tests/test_scale_requests_2026_12_29.py::test_line_pass_rules_match_lookup_revision`에서 보류 사유를 바꾸자 이전 원장 대조값이 달라져 버전을 올리라는 안내가 나왔다.
* `backend/tests/test_scale_requests_2026_12_29.py::test_revised_lookup_reads_all_until_background_fill_finishes`에서 버전 번호를 1로 고정하자 규칙이 바뀌어도 완료로 나왔다.
* `backend/tests/test_scale_requests_2026_12_29.py::test_startup_repairs_only_one_chunk_of_changed_bodies_at_a_time`에서 변경된 행의 정리를 건너뛰자 첫 처리 후에도 97건이 더 남았다.

잘못을 넣었던 세 파일을 복원하고 개발 서버 mvr에서 `test_scale_requests_2026_12_29.py` 전체를 다시 실행했다. 7건 모두 통과했다. 앞의 431건에 다시 더하지 않았다. 이번에 시작한 측정과 시험 프로세스가 모두 끝났고 프로세스 목록에 확인용 셸만 남은 것을 확인한 뒤 `mvr --drop`으로 작업 사본과 임시 자료를 정리했다.

처음 8개 파일을 실행한 뒤에는 측정용 파일만 수정해 시험 모델의 평가 기준으로 실제 현장 근거 계산을 거치게 했다(`55b229ecf`). 추가 수정에 대해 새로 CI를 실행하지 않았고, 앞서 의뢰한 결과도 기다리지 않았다. 전체 백엔드 시험은 통합본에서 진행한다.

### 처음 실행한 파일

개발 서버 mvr에서 최종 시험 커밋 `d120b8bbc0`의 백엔드 31개 파일을 실행했다. 합계 751건 통과, 예상 실패 16건, 건너뜀과 일반 실패 각각 0건이었다. 앞선 `88d7ee0828`에서 통과한 553건과 예상 실패 16건, 추가로 확인한 사진 목록 14건과 진행 수치 30건은 재실행 결과에 포함된다. 앞선 확인에서 별도로 통과한 집계 162건과 새 대조 3건은 이 합계에 다시 더하지 않았다. 아래 파일명은 모두 `backend/tests/` 기준이다.

* 268건 통과. `test_scale_requests_2026_12_29.py`, `test_upgrade_changes_2026_12_23.py`, `test_field_tally_2026_12_24.py`, `test_index_fill_2026_12_27.py`.
* 93건 통과, 예상 실패 2건. `test_review_security_third*.py` 13개, `test_crosscheck_assistant_door_2026_12_25_names.py`, `test_crosscheck_deletion*2026_12_24.py` 3개.
* 59건 통과, 예상 실패 4건. `test_crosscheck_explain_merge_2026_12_28.py`, `test_crosscheck_good_label_seams_2026_12_26.py`, `test_crosscheck_integration_repairs_2026_12_27.py`.
* 177건 통과, 예상 실패 10건. `test_crosscheck_rounds_sixth_2026_12_26.py`, `test_crosscheck_upgrade_merge_2026_12_28.py`, `test_v2_operation_trends.py`, `test_v2_field_learning.py`, `test_pass_progress.py`.
* 154건 통과. `test_field_evidence.py`, `test_earlier_records_2026_12_24.py`.

제품 코드가 같은 `88d7ee0828`에서 개발 서버 mvr로 `web/src/api/fake/fieldEvidence.test.ts`, `web/src/assistant/RunTimeline.test.ts`, `web/src/assistant/trendSummary.test.ts`의 단위 시험 145건이 통과했다.

브라우저 시험도 개발 서버 mvr에서 실행했다. 실제 백엔드를 연결한 `web/e2e-http/`의 `operation-after-changes.spec.ts`, `sf-admin.spec.ts`, `storage-refusal.spec.ts`, `trends.spec.ts` 20건과 `web/e2e-team/`의 `line-resume.spec.ts`, `second-check-switch.spec.ts` 3건이 전부 통과했다. 화면 변경이 없어 별도 화면 캡처는 만들지 않았다.

개발 서버에서 시작한 측정, pytest, 웹 단위 시험, 브라우저, 임시 HTTP·팀 서버와 시험용 로그인 서버의 종료를 확인했다. 사용한 두 웹 포트가 비었고 작업 경로와 임시 폴더를 쓰는 프로세스가 남지 않았다. `mvr --drop`으로 서버 작업 사본과 임시 자료를 정리했다. 로컬 CI 대기 명령은 종료했고 제출한 원격 시험은 그대로 두었다.

### CI에 보낸 범위

관련 모듈과 함수, 집계 키, 경로를 검색해 고른 파일 중 공개할 수 있는 121개는 mvg pytest 실행 52311922911에 보냈다. 앞서 대기하던 52308857761은 위 시험 수정 후 새 실행으로 대체했다. 대기 중인 결과는 위 통과 건수에 포함하지 않았다.

<details>
<summary>backend/tests 아래의 CI 시험 파일 121개</summary>

```text
test_acceptance_clock.py
test_acceptance_inspection_policy.py
test_alert_mail.py
test_answer_of_the_model_2026_12_25.py
test_api_v2_report_cover.py
test_assistant_trends.py
test_camera_preview_upgrade.py
test_carried_decisions.py
test_count_of_both_sides_2026_12_25.py
test_crosscheck_drift_2026_12_20.py
test_crosscheck_evalsheet_2026_12_22.py
test_crosscheck_explain_round3_2026_12_22.py
test_crosscheck_firstday_2026_12_22.py
test_crosscheck_fixes.py
test_crosscheck_guard_2026_12_22.py
test_crosscheck_join_2026_12_23.py
test_crosscheck_join_3c_2026_12_24.py
test_crosscheck_join_recheck_4_2026_12_24.py
test_crosscheck_join_recheck_5_2026_12_24.py
test_crosscheck_join_recheck_6_2026_12_24.py
test_crosscheck_linehard_2026_12_22.py
test_crosscheck_lineorig_2026_12_22.py
test_crosscheck_lineorig_round2_2026_12_22.py
test_crosscheck_mutation_2026_12_17.py
test_crosscheck_paths.py
test_crosscheck_perf_round3_2026_12_22.py
test_crosscheck_regionalign_2026_12_22.py
test_crosscheck_regionalign_round2_2026_12_22.py
test_crosscheck_resultcounts_2026_12_22.py
test_crosscheck_review_guard_2026_12_20.py
test_crosscheck_verdict.py
test_crosscheck_verdict_second_2026_12_19.py
test_day_one_calibration.py
test_day_one_routing.py
test_decision_summary.py
test_drift_hold_paths.py
test_drift_watch.py
test_earlier_good_name_by_a_photo_2026_12_26.py
test_earlier_records_2026_12_24.py
test_edge_labels_2026_12_27.py
test_ended_name_of_the_good_label_2026_12_26.py
test_evaluation_files_2026_12_25.py
test_evaluation_orientation_2026_12_22.py
test_evaluation_sheet_basis.py
test_evaluation_sheets.py
test_every_page_answers_as_the_doors_2026_12_26.py
test_every_shared_reason_ends_in_a_round_2026_12_25.py
test_evidence_outlook.py
test_field_evidence.py
test_field_learning_stops.py
test_field_photos_mark_a_whole_search_2026_12_25.py
test_field_tally_2026_12_24.py
test_first_opinion_reader_2026_12_23.py
test_first_opinion_unseen_2026_12_22.py
test_good_label_readers_2026_12_24.py
test_held_files_2026_12_27.py
test_history_entries_2026_12_24.py
test_hold_reasons_across_paths.py
test_index_fill_2026_12_27.py
test_inspection_carry.py
test_inspection_region.py
test_inspection_runs.py
test_join_secondlabel_2026_12_26.py
test_kept_line_photos.py
test_legacy_decision_projection.py
test_line_capture_2026_12_22.py
test_line_capture_evidence.py
test_line_commissioning.py
test_line_first_reject_2026_12_22.py
test_line_inference.py
test_line_join_2026_12_23.py
test_line_originals.py
test_line_originals_ledger.py
test_line_photo_parts.py
test_line_prerequisites_2026_12_22.py
test_line_replay.py
test_missed_evidence.py
test_model_without_the_good_class_2026_12_26.py
test_names_of_deleted_labels_2026_12_25.py
test_notice_follow_2026_12_23.py
test_older_anomaly_inputs_after_a_move_2026_12_24.py
test_one_checked_reading_2026_12_25.py
test_one_verdict_at_every_exit.py
test_only_the_learned_good_class_passes_2026_12_26.py
test_operating_model.py
test_operations_stage2.py
test_pass_progress.py
test_photo_hold_gap_2026_12_22.py
test_polish_safety.py
test_progress_estimate.py
test_quality_review_share.py
test_quiet_ledger_2026_12_23.py
test_record_recovery_2026_12_23.py
test_region_hidden.py
test_review_claude_guard_2026_12_22.py
test_review_counts.py
test_review_gemini_recheck_guidance_2026_12_22.py
test_review_pace_2026_12_20.py
test_review_realdata_fixes_2026_12_18.py
test_review_upgrade.py
test_review_verdict_fixes_2026_12_18.py
test_scale_requests_2026_12_29.py
test_settled_agreement_2026_12_23.py
test_sf_train_waiting.py
test_shown_photo_2026_12_22.py
test_single_photo_door_2026_12_25.py
test_stored_values_2026_12_26.py
test_unclear_answers_hold_2026_12_25.py
test_unmatched_records_2026_12_23.py
test_unmatched_withheld_2026_12_25.py
test_unproven_side_values_2026_12_22.py
test_unreadable_action_2026_12_25.py
test_unreadable_files_2026_12_24.py
test_unsupported_good_2026_12_24.py
test_upgrade_changes_2026_12_23.py
test_v2_field_learning.py
test_v2_operation_trends.py
test_v2_oriented.py
test_verdict_enumeration.py
test_waiting_pass_outputs_2026_12_22.py
test_weak_model_no_pass_2026_12_25.py
```

</details>
