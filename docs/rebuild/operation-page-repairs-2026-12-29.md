# 검사·운영·관리 화면 수정 기록 (2026-12-29)

| 항목 | 이전 | 수정 후와 함께 확인한 곳 | 시험 |
|---|---|---|---|
| A1 | 같은 이름을 받은 다른 폴더를 읽거나 썼습니다. | 입력과 출력 각각 등록 번호와 해당 경로를 대조합니다. 달라지면 409로 멈추고 목록을 다시 읽어 선택을 비웁니다. 표식을 생략한 요청과 중지한 실시간 검사의 재시작은 종전대로 처리합니다. 복사 대상이 사라지면 복사 여부를 다시 묻습니다. | 장수·검사·실시간 입력과 사본·결과 복사·이름표 가져오기 × 이름 교환·표식 없음·이름 변경·삭제, 실시간 시작 |
| A2 | 이름 안의 두 칸이 한 칸으로 줄었습니다. | 현장 후보와 학습·조건 탐색의 선택값을 명시했습니다. 변환과 저장은 이미 두 칸을 보존했습니다. | 현장 후보 선택, 전송값과 저장값 대조 |
| A4·C1 | 새로 고치면 다른 프로젝트가 열렸고 조회 실패도 빈 목록처럼 보였습니다. | 주소에 프로젝트를 남깁니다. 없거나 열 수 없으면 알립니다. 목록 조회 실패 때 다시 시도할 수 있습니다. 같은 선택 함수를 쓰는 다른 화면은 없었습니다. | 두 번째 프로젝트로 새로 고침, 없는 번호, 목록 실패와 빈 목록 |
| A3 | 탭을 바꾸면 쓰던 글이 사라졌습니다. | 같은 창에서 프로젝트와 종류별로 편집을 시작한 판과 글을 보관합니다. 다른 사람이 저장해도 글은 남습니다. | 다른 탭과 자료 화면 왕복, 저장·취소 |
| B2 | 처리한 실시간 재검도 추이에서 기다렸습니다. | 검사·사람에게 보낸 수에는 남기고 확인 대기에서 뺐습니다. 기존 일별 집계를 11판으로 다시 채웁니다. 기록 검색과 복구는 재검 이력을 유지합니다. | 새 장부와 이전 장부 재집계 |
| B1 | REVIEW라는 종류에 처리 완료가 섞였습니다. | 검사와 분류 결과 모두 사진 없이 닫은 수를 따로 표시합니다. | REVIEW·OK·NG 이름과 처리 완료 |
| B4 | 실제보다 적은 삭제 상한을 예고했습니다. | 다음 성공 때 남길 수와 현재 폴더의 파일 수를 알립니다. 모르는 수는 따로 알립니다. | 백업 보관 개수 줄이기 |
| B3 | 같은 시각을 다르게 적으면 날짜 경계에서 빠졌습니다. | 저장할 때 본문과 검색용 시각을 UTC로 통일합니다. 기존 자료와 색인 구조는 바꾸지 않았습니다. | 같은 순간의 두 표기, 현장 날짜 경계 |
| D1 | 이름을 고치면 키보드 초점이 사라졌습니다. | 오늘·등록 폴더·정의서에서 원래 단추로 돌아갑니다. 삭제 후 다음 행, 마지막이면 앞 행으로 갑니다. 허용 경로와 보류 해제도 확인했습니다. | 이름 저장·취소·삭제, 정의 저장, 허용 해제, 보류 해제 |
| 오늘 검사 | 일부를 읽지 못한 라인 불합격을 재검이라고 안내하고 없는 검사를 열었습니다. | 불합격으로 센 기록에 불합격을 표시합니다. 라인은 결정 번호 전체로 기록을 찾고 다른 건은 검사를 엽니다. 집계에 빠진 기록도 번호로 찾습니다. | 손상된 결정의 집계·검색, 두 링크 대조 |

## 확인 범위와 남은 일

각 실행의 수는 통과·실패·건너뜀 순입니다. 같은 시험을 다시 실행한 수는 더하지 않았습니다.

| 실행 | 결과 |
|---|---|
| mvr 웹 | 의존 항목 설치 뒤 타입 검사와 린트 통과. 단위 3,147·1·0. 설명서 수정 후 4개 파일 190·0·0(설명서 117, 독자 시험 3 포함). 마지막 변경 파일의 린트와 웹 타입 검사 통과, 폴더 선택 6·0·0. |
| mvr 백엔드 | A1 먼저 25·0·0(미선택 2). 이후 공개 실행 제외 파일과 지정 파일 등 29개 595·0·0(예상 실패 27). 독자 시험 29건과 교체 사진·추이·미대조 기록 시험 포함. API 유형 두 가지와 도우미 적용 목록을 두 차례 생성했습니다. |
| mvg pytest 52449550920 | 관련 파일 303개 10,496·12·19(예상 실패 125, 수집 오류 1). 폴더 목록과 복원 통보 시각의 기대값 수정 후 mvr 두 파일 56·0·0. 나머지는 수정 전 서버 코드 `533baf0fe3`에서도 mvr 0·10·0이었습니다. 두 비교 모두 `-p no:mv_free_apps`를 썼습니다. |
| mvg pytest 52469503346 | 수집이 중단된 묶음의 백엔드 16개 파일 657·0·2(예상 실패 4). 함수 이름이 비슷해 섞인 `integrations/tests/test_spool_hold.py`는 모듈을 찾지 못해 mvr에서 전용 환경을 갖춰 43·0·7. |
| mvg browser 52457715280 | 60개 파일 755·0·0(오류 1). 시간 초과가 난 회전 편집기 파일은 mvr 5·0·0. |
| mvg http 52460849728 | 51개 파일 372·1·3(오류 2). 자동으로 갱신한 폴더와 주소의 프로젝트를 확인하도록 수정했습니다. 세 파일을 mvg http 52473351290에서 다시 실행해 12·0·0. |
| mvg team 52475877413 | 관련 12개 파일을 요청했습니다. 보고 시점에는 결과를 기다리고 있습니다. |
| mvr 브라우저 | 독자 시험 4·1·0. 편집 양식에서 취소 단추를 찾도록 고친 뒤 5·0·0. 변화 감지 5·0·0, 폴더 선택 15·0·0. 임시 화면 확인 각 1건씩 네 번 통과. 두 번째에 넣지 못한 등록 변경 응답은 따로 대조했습니다. |

개발 서버에서 오늘·검사 시작과 등록 변경 오류·실시간·검사 결과와 복사·이름표 가져오기와 현장 후보·학습과 조건 탐색·불량 정의서·운영 현황과 추이·결정 기록(없는 프로젝트, 빈 목록, 실패 포함)·백업·서버 폴더와 허용 경로를 1366×768과 1920×1080에서 보았습니다. 일부 상태는 가상 응답으로 만들었습니다. 모든 대화상자의 초점을 개별 검증하지는 못했습니다.

두 사람 확인 관련 실패 8건과 예상과 달리 통과한 2건은 작업 범위 밖이라 그대로 두었습니다. 전체 백엔드 시험은 실행하지 않았습니다. 개발 서버에서 제가 시작한 시험과 브라우저 프로세스가 모두 끝나고 포트가 비었음을 확인한 뒤 `mvr --drop`으로 작업 사본을 지웠습니다.

<details>
<summary>실패하거나 실행 오류가 난 시험 이름</summary>

- `backend/tests/test_earlier_forms_2026_12_24.py::test_which_of_them_are_entered[it is in the history]`
- `backend/tests/test_earlier_forms_2026_12_24.py::test_what_was_said_after_the_answer_about_a_frozen_decision[the objector's undo]`
- `backend/tests/test_earlier_forms_2026_12_24.py::test_an_agreement_with_a_frozen_reject_is_a_second_defect_opinion`
- `backend/tests/test_restore_followup.py::test_a_restored_project_holds_its_notices_until_a_receiver_is_registered`
- `backend/tests/test_crosscheck_join_recheck_6_2026_12_24.py::test_the_third_inspection_counts_what_its_photo_says[0]`
- `backend/tests/test_crosscheck_join_recheck_6_2026_12_24.py::test_the_third_inspection_counts_what_its_photo_says[100]`
- `backend/tests/test_api_v2_home_operations.py::test_folder_registration_permissions_and_paths`
- `backend/tests/test_unmatched_withheld_2026_12_25.py::test_an_action_that_says_another_one_tells_nothing_of_the_first_person[a disagreement on the row of the decision-good-False]`
- `backend/tests/test_unmatched_withheld_2026_12_25.py::test_an_action_that_says_another_one_tells_nothing_of_the_first_person[an undo on the row of the decision-good-False]`
- `backend/tests/test_unmatched_withheld_2026_12_25.py::test_an_action_that_says_another_one_tells_nothing_of_the_first_person[passed again, the last row says undo-good-False]`
- `backend/tests/test_unmatched_withheld_2026_12_25.py::test_an_action_that_says_another_one_tells_nothing_of_the_first_person[content carried without a source-good-False]`
- `backend/tests/test_unmatched_withheld_2026_12_25.py::test_with_the_check_off_nothing_is_withheld`
- `oriented.spec.ts :: 편집기: 회전 박스를 그리고 숫자·키보드·손잡이로 돌리고, 머리 방향을 한 번에 뒤집는다`
- `apply.spec.ts :: 폴더 검사: 등록 폴더를 검사하고, 처리하지 못한 사진을 재검으로 남기며, 재검을 한 장씩 확정하고, 결과를 저장한다. 그리고 모델 패키지를 내려받는다`
- `backup-status.spec.ts :: 복원한 백업의 기준 시각과 첫 판정 시각을 대조한 뒤 전체 기간의 결정 기록을 연다`
- `line.spec.ts :: 실시간 검사를 시작해 사진이 들어오는 대로 판정하고, 일시 정지·재개·중지하며, 결정 기록과 통보 주소를 서버 값과 맞춰 본다`
- `D1 오늘에서 이름을 저장하면 키보드 초점이 같은 줄에 남는다`
- `src/screens/help/manual.test.ts > 화면 안의 사용 설명서 > 운영 추이에서 조회한 기간을 유지한 채 기록을 찾고 비운영 검사와 부품 번호를 파일에서 대조한다`

</details>

## 설명서 반영 문장

관리자 5절에 결정 번호 전체 일치 안내 한 줄을 반영했습니다. 나머지는 다음과 같이 제안합니다.

- 관리자 5절 「`관리` → `결정 기록`에서 프로젝트를 고릅니다.」 뒤에 「프로젝트와 조회 조건은 주소에 함께 남습니다. 목록을 읽지 못하면 다시 시도하십시오.」
- 관리자 폴더 검사 「선택한 이름이 바뀌면 검사를 시작하지 말고 등록을 확인합니다.」 → 「선택한 폴더의 등록이 바뀌면 새 목록에서 폴더를 다시 선택하십시오.」
- 이름표 작성 지침 불량 정의서 「담당자와 관리자가 `정의 고치기`로 고치고, 라벨러와 확인자는 읽기만 합니다.」 뒤에 「같은 창에서 다른 화면을 보고 돌아와도 저장하거나 취소할 때까지 종류별로 쓰던 글이 남습니다.」
- 관리자 운영 추이 「이미 확인을 마친 재검도 재검률에 포함합니다.」 뒤에 「사진 없이 처리한 건은 검사와 재검에 포함하며 확인 대기와 종류별 장수에서 뺍니다.」
- 관리자 보관 개수 「줄이면 다음 백업 때 오래된 백업부터 지워집니다.」 → 「다음 예약 백업이 성공하면 새 백업을 포함해 설정한 개수만 남기고 오래된 예약 백업을 지웁니다.」
- 관리자 오늘 검사 「일부만 읽었다는 안내가 있으면 전체 수량과 마지막 시각을 결정 기록에서 대조하십시오.」 뒤에 「일부 이력을 읽지 못해도 불합격은 그대로 셉니다. 라인 판정은 기록에서, 그 밖의 판정은 검사에서 확인하십시오.」
