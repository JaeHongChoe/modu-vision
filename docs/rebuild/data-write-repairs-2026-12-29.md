# 삭제와 변경 전에 다시 확인하는 값 (12월 29일)

서버는 저장할 때 화면에서 본 값과 대조한다. 달라졌으면 409와 현재 값을 보내며, 화면은 다시 읽고 사용자가 직접 결정할 때까지 기다린다. 비교값을 생략한 기존 호출은 유지했다. D15 전사 편집은 별도 작업이다.

|대조표|이전 위험 → 바꾼 동작|재현 시험에서 확인할 내용|
|---|---|---|
|D01|수정한 사진까지 삭제·제외 → 선택한 사진의 수정 번호를 모두 비교|한 장과 두 장, 한 장만 바뀌어도 모두 보존|
|D03·08|첫 제외 알림으로 재제외까지 취소·삭제 → 복원할 때만 수정 번호를 올림|복원 후 그대로 다시 제외해도 옛 요청 거절|
|D14|파일만 남음 → 삭제 기록을 먼저 쓰고 실제로 지운 파일의 행만 정리|파일 사용 중 재시도, 파일 삭제 직후 중단 복구|
|D04|불량 칸이 양품으로 바뀜 → 옮기거나 가져올 칸만 양품 지정 대조|한 장·묶음 이동, 사진·이름표 가져오기. 긴 업로드는 첫 묶음에서 대조|
|D05·06·09|늦은 저장이 새 값을 덮음 → 크기·전처리·일치 기준·이름·방향·유형별 대조|미설정·재전송·입력 중 새로 읽기|
|D07|다시 쓴 정의 삭제 → 삭제할 때도 정의서 버전 확인|같은 이름으로 다시 만든 정의 보존|
|D02|이름·수량이 달라도 프로젝트 삭제 → 사진·학습 모델 수와 이름·합격 보류 건수 재확인|다른 이름·수량은 거절, 사진의 분류만 바뀌면 허용|
|D11|보관 메모를 붙여도 모델 삭제 → 이름과 메모 확인|메모만 변경해도 보호, 삭제 후 파일 정리는 그대로|
|D10|이름에 /가 있으면 정의 저장 불가 → 이름을 주소의 질의 값으로 전달|정의 편집·기준 사진 추가·정의 삭제, 종전 주소 유지|
|D12|만들다 만 프로젝트 노출 → 초기값 저장 후 폴더 공개|저장 공간 오류 뒤 재시도하면 한 건|
|D13|첫 기록 실패 뒤 계속 사용 중 → 시작 실패 시 자리 반환|첫 기록·스레드 오류와 재시도, 초안·임베딩·평가 접수|

주소의 나머지 변수는 번호·등록 키·정해진 선택지였다. 도우미 승인 요청에서 비교값은 실행값에 묶되 변경할 값으로 표시하지 않는다. 빠져 있던 사진 검색 조건 이름도 추가했다. 최소 크기·일치 기준·정의서는 담당자가 직접 고치는 화면이라 승인 도구가 없다.

## 함께 발견한 지연

개발 서버에서 합성 사진 10만 장 중 5천 장을 옮기고 같은 사진을 삭제했다. 변경 전후 각각 한 번씩 측정했다. 괄호는 요청 직전 1분 평균 부하다. 네 요청 모두 200이었다.

|동작|변경 전|변경 후|고친 곳|
|---|---:|---:|---|
|이동|343.47초 (37.35)|10.02초 (28.80)|같은 폴더가 비었는지 한 번만 확인|
|삭제|170.10초 (29.83)|21.55초 (29.65)|파일마다 다시 쓰던 삭제 계획을 한 번에 기록|

## 원 대조표 A에서 이전 값을 따로 보내지 않는 경우

|행|이유 또는 남은 일|
|---|---|
|3·5·33·37·66|정책·정의·모델 설명·운영 지정·파일 재검색은 화면이 보내는 비교값을 옛 호출에서 생략할 수 있다.|
|7·84|기준 사진과 스냅샷은 고유 번호로 지운다. 같은 번호로 내용을 바꾸는 경로가 없다.|
|11·16·18·19·43·52|여러 묶음은 최초에만 양품 지정을 확인한다. 초안·평가·문자 판독기는 시작 때 자료로 새로 만든다.|
|14·15·31·36·81|중지는 실행 번호와 상태 또는 비교 조건을 확인한다. 31은 같은 조건으로 다시 실행한 경우를 구별하지 못한다.|
|24·25·27·28|빈 이름표 삭제와 이름 변경은 현재 사용 여부와 이름 이력을 본다. 같은 이름 재사용은 남는다.|
|34·51·75|가속 해제는 현 설정을 그대로 지운다(미해결). 측정값과 임시 제안은 재계산 결과로 바꾼다.|
|56·57·58·71|촬영 정보·태그·담당자와 CSV 적용은 이전 값 비교가 없다(미해결). 부품 키는 별도 비교값을 보낼 때만 보호한다.|
|62·65|조건 전체 제외는 대상 번호 집합을 비교한다. 이동 취소는 수정 번호가 다른 사진을 건너뛴다.|

## 설명서에 반영할 문장

- data-organize.md 139행 “확인 창을 거치며 되돌릴 수 없습니다.” → “영구 삭제는 되돌릴 수 없습니다. 다시 제외한 사진이 있으면 목록을 확인하십시오. 파일을 지우지 못한 사진은 제외함에 남습니다.”
- data-organize.md 143행 “선택 막대의 `삭제`는 사진을 바로 영구 삭제합니다.” → “선택한 사진 중 한 장이라도 바뀌면 삭제하거나 제외하지 않습니다. 나머지는 선택한 채로 남습니다.”
- administrator.md 1031행 “프로젝트를 삭제하면 두 종류가 모두 지워집니다.” → “프로젝트 이름, 사진과 학습 모델 수, 합격 보류 건수를 확인하십시오. 프로젝트를 삭제하면 두 종류가 모두 지워집니다.”
- administrator.md 772행 “모델을 삭제하면 그 모델로 새 사진을 검사하거나 운영 모델로 지정할 수 없습니다.” → “모델 이름과 메모를 다시 확인하십시오. 삭제한 모델은 검사나 운영에 쓸 수 없습니다.”

## 확인한 범위

- 개발 서버(mvr)에서 재현 32건을 포함해 호스팅에서 빠지는 시험과 지정 파일 28개를 실행했다. 344건 통과, 예상 실패 27건이다. 연동 3개 파일은 63건 통과, 2건 건너뜀이다. 전체 백엔드 검사는 통합 때 진행한다. 세 생성기를 실행했다.
- mvr에서 웹 타입 검사와 린트가 통과했고 단위 시험 340개 파일 3,150건이 통과했다. 두 창으로 시험한 삭제·재제외·이동·프로젝트 삭제·입력 중 갱신 5건과 화면 확인용 6건도 통과했다.
- 1366×768과 1920×1080으로 시작 화면, 사진 분류·제외함·가져오기, 최소 크기·라벨 일치 기준·정의서, 전처리, 모델 삭제, 결과를 확인했다. 제외함에 가려진 안내를 안으로 옮겨 다시 확인했다. 설명서 문장을 그대로 요구하는 화면 시험은 없었다.
- mvg browser 52463341972에서 35개 파일 293건이 통과하고 35건은 건너뛰었다.
- 수정 중 mvg pytest 52456341867에서 5,880건 통과, 28건 실패, 수집 오류 2건, 예상 실패 72건, 건너뜀 50건이었다. 연동 환경 오류 2건은 위 전용 환경에서, 승인 표시·제외 판 오류 5건은 수정 후 mvr에서 통과했다. 두 번째 검사 시험은 범위 밖이라 손대지 않았다.
- mvr에서 답변 대기·두 번째 검사 3개 파일을 다시 실행했다. 기본 설정과 `-p no:mv_free_apps` 모두 66건 통과와 같은 23건 실패였다. 바뀐 값은 `evaluation-sheet-preview`의 `countedAt`과 `inputs.previewId`였다.
- mvg http 52465182334에서 44개 파일 405건 통과, 5건 실패, 2건 건너뜀. 사라진 칸에는 이름 변경 안내를 우선하고 이전 형식 사진의 시험 자료에 수정 번호를 넣었다. mvr 재검사 6건 중 5건 통과. 회전 박스 목록은 긴 이름을 줄이지만 시험은 전체 이름을 요구한다. 이 화면과 시험은 변경하지 않았다.
- mvg assistant 52474462237에서 승인 도우미 시험 47건이 통과했다.
- mvg team 52475760569에서 13개 파일 97건이 통과했다.
- mvg http 52477480279에서 분류판·이전 형식 사진·두 창 시험 3개 파일 57건이 모두 통과했다.
- 마지막 코드 510d6441be에서 mvg pytest 52478567869로 관련 파일 101개를 추가 실행했다. 인계 시 두 작업 모두 진행 중이어서 결과 수에는 넣지 않았다.
- 개발 서버에서 시험·측정·화면 확인용 프로세스와 두 포트를 확인했다. 모두 종료됐으며 `mvr --drop`으로 작업 폴더를 정리했다.

<details>
<summary>실패한 시험 이름 (첫 23건과 회전 박스 1건은 미해결)</summary>

```text
backend/tests/test_review_claude_guard_2026_12_22.py::test_a_live_inspection_leaves_out_only_what_was_said[OK-inspector]
backend/tests/test_review_claude_guard_2026_12_22.py::test_a_live_inspection_leaves_out_only_what_was_said[OK-manager]
backend/tests/test_review_claude_guard_2026_12_22.py::test_a_live_inspection_leaves_out_only_what_was_said[NG-inspector]
backend/tests/test_review_claude_guard_2026_12_22.py::test_a_live_inspection_leaves_out_only_what_was_said[NG-manager]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said[inspector-photo]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said[inspector-part]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said[manager-photo]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_pass_of_a_line_photo_reads_as_a_recheck_without_what_was_said[manager-part]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[review-inspector-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[review-inspector-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[review-manager-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[review-manager-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[model-reject-inspector-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[model-reject-inspector-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[model-reject-manager-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_first_opinion_changes_no_verdict_or_number_by_who_reads[model-reject-manager-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[viewer-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[viewer-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[labeller-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[labeller-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[manager-OK]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_nothing_is_left_out_for_who_cannot_decide_second[manager-NG]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_deleted_inspection_keeps_one_set_of_counts
backend/tests/test_good_label_waiting_2026_12_24.py::test_a_class_with_waiting_photos_does_not_become_the_good_label[OK]
backend/tests/test_good_label_waiting_2026_12_24.py::test_a_class_with_waiting_photos_does_not_become_the_good_label[None]
backend/tests/test_open_request_2026_12_24.py::test_a_renamed_class_and_a_restored_photo_still_wait_for_the_answer
backend/tests/test_assistant_write_values.py::test_every_write_binds_each_displayed_value_to_the_dispatched_payload
backend/tests/test_assistant_write_values.py::test_a_left_out_field_shows_a_default_only_where_the_route_stores_it
integrations/tests/test_doctor.py
integrations/tests/test_soak.py
src/api/fake/organize.test.ts > 가짜 사진 화면 일괄 작업 > 제외한 사진은 목록에서 빠지고 되돌리면 같은 이름표로 돌아온다
backend/tests/bench_fx_writes.py::test_scale
class-board.spec.ts :: 1366x768 › 여러 장을 옮기는 중 양품 이름이 바뀌면 이전 이름을 다시 만들지 않는다
class-board.spec.ts :: 1920x1080 › 여러 장을 옮기는 중 양품 이름이 바뀌면 이전 이름을 다시 만들지 않는다
oriented.spec.ts :: 회전 박스의 긴 이름과 각도는 맞춤과 100%에서 손잡이와 겹치지 않습니다
input-upgrade.spec.ts :: detection: 이전 버전에서 잘못 읽은 사진은 막고 다음 사진으로 이동한다
input-upgrade.spec.ts :: segmentation: 이전 버전에서 잘못 읽은 사진은 막고 다음 사진으로 이동한다
```

임시 성능 시험은 합성 파일 한 개에 걸 수 있는 링크 수를 초과해 원본을 네 개로 나눴다. 웹 시험은 제외 응답의 판 번호를 함께 검증하도록 고쳤다.
</details>
