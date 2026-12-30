# 응답을 잃어도 한 번만 접수하기 · 2026-12-29

## 화면과 사용 설명서

프로젝트 만들기(N1·N9), 학습(N5), 다시 평가(N6), 서버 폴더 검사(N7), 사진을 끌어 넣은 검사(N8), 실시간 검사(N10)에 적용했습니다. 프로젝트를 만드는 동안 입력한 이름과 선택은 그대로 유지됩니다. 상태 안내는 화면 읽기 프로그램에도 전달됩니다. 실시간 검사는 이미 시작한 검사를 열고, 재평가는 같은 작업의 완료를 기다립니다. 사진 검사는 접수 내역을 먼저 물어보고 내역이 없을 때만 다시 전송합니다.

> 응답이 끊기면 시작 여부를 세 번 확인합니다. 확인하는 동안에는 시작 단추를 다시 누를 수 없습니다. 확인하지 못했다는 안내가 나오면 연결된 뒤 같은 화면에서 입력을 그대로 두고 다시 누르십시오. 이미 접수한 작업이 있으면 그 결과를 보여 드립니다. 폴더, 사진, 이름이나 모델을 바꾸면 새 요청으로 처리합니다. 서버에서 접수를 거절한 경우에는 안내한 사유를 먼저 해결하십시오.

## 새 항목을 만드는 POST

| 경로 또는 작업 | 종전의 두 번째 요청 | 변경 후 |
|---|---|---|
| projects, models/…/evaluations | 프로젝트·평가가 하나 더 생김 | 생성 당시 응답 또는 같은 평가 작업·기록 |
| inspections/folder·upload·watch | 중복 검사 또는 폴더 사용 중 | 같은 접수 번호. upload는 GET inspections의 idempotencyKey로 조회 |
| imports/reserve·imports, training·training/search | 빈 예약은 만료. 사진과 후보 탐색은 기존 키 지원. 일반 학습은 화면이 실패로 표시 | 가져오기는 오류 구분을 공유. 학습과 탐색은 번호 유지 |
| evaluation-sheets, 평가표·모델·검사의 reports | 미리보기 만료 또는 별도 보고서 | 저장한 평가표나 발행 작업 재조회 |
| snapshots, defect-book/classes/…/references, inspections/…/copy | 같은 이름 거절 또는 기준 사진·출력 폴더 추가 | 기존 목록·사진·복사 내역 |
| prelabel-jobs, label-drafts/similar·convert·examples | 중복 초안 또는 작업 중 거절 | 사진에 남아 있는 초안이나 최근 20개 작업에서 조회 |
| smart-proposal, smart-embedding-jobs | 제안 교체·특징 계산 반복 | 사진별 현 제안, 서버 메모리에 남은 작업만 재사용 |
| ocr/readers·fine-tune, enhancement/training | 읽기 모델 추가 또는 추가 학습 | 기존 모델·작업 조회 |
| models/compare·unseen, 현장 compare, acceleration/checks | 비교·가속 시험 반복 | 같은 결과나 작업 조회. 비교는 최근 200건과 진행 중인 작업 보관 |
| models/…/timing, upgrade-readiness/check | 앞 작업 종료 후 다시 측정 | 마지막 기록이 남아 있는 동안 재사용 |
| sample-project, 현장 candidates·holdout, calibration·rollback | 소유자·이름·사진·기준 판으로 중복 확인 또는 거절 | 기존 처리 유지 |
| label-imports와 apply, 전사 가져오기, 사전 학습 파일 업로드·완료 | 미리보기·적용, 기존 사진 갱신, 이어 올리기 | 기존 처리 유지. 그리기·저장·가져오기 범위와 분리 |
| 알림 메일·웹훅 시험 전송과 재시도 | 한 번 더 보낼 수 있음 | 자동으로 다시 보내지 않음. 외부 수신 여부는 확인 불가 |
| 폴더·계정·이름표 등록, 이름표 확인 요청, 작업 취소, 백업·복구 연습 | 이름 중복 거절, 기존 요청이나 작업 상태 확인, 진행 중인 백업과 중복 실행 차단 | 기존 처리 유지 |

생산 라인 연결, 단순 조회·미리보기·기존 항목 편집은 제외했습니다. 도우미는 승인 카드 번호로 생성 작업 23종을 한 번씩만 요청합니다. 응답을 잃으면 접수 여부를 확인하지 못했다고 안내합니다.

## 확인과 한계

mvr 개발 서버에서 `scale` 자료로 프로젝트 200개와 검사 300건을 만들었습니다. 검사마다 합성 사진 기록 1만 행을 복제했고 사진 파일은 첫 검사에만 두었습니다. 부하 평균(1·5·15분) 37.89·40.89·42.69에서 사진 10만 장이 든 프로젝트 조회는 1.704 / 4.999 / 1.705 ms, 검사 조회는 1.292 / 1.339 / 2.904 ms였습니다. HTTP 전송을 제외한 서버 함수 호출은 모두 20 ms 이내였습니다.

| 시험 (코드 `6eacf45135`) | 통과 | 예상 실패 | 건너뜀 | 실패·오류 |
|---|---:|---:|---:|---:|
| mvr 백엔드 29개 파일 | 371 | 19 | 0 | 1 |
| mvr 정리 플러그인을 끄고 재시험 2개 파일 | 104 | 10 | 0 | 1 |
| mvr 연동(`test_line_sequences`, `test_no_photo_lost`) | 67 | 0 | 3 | 0 |
| mvr 웹 단위 355개 파일 | 3,231 | 1 | 0 | 0 |
| mvr 브라우저 응답 유실·화면 확인 | 16 | 8 | 0 | 0 |
| mvr 빌드한 화면 12개 파일 | 111 | 0 | 0 | 0 |
| mvr 팀 서버 10개 파일 | 56 | 0 | 2 | 0 |
| mvg http 52510393826, 46개 파일 | 301 | 0 | 2 | 2 |
| mvg pytest 52521891689, 226개 파일 | 8,532 | 62 | 84 | 14 |
| mvg pytest 52532099192, 한 프로세스로 6개 파일 재시험 | 174 | 0 | 14 | 14 |
| mvr 실패 14건 대조, 변경 전 / 변경 후 | 0 | 0 | 0 | 14 / 14 |
| mvg assistant 52534831934 | 48 | 0 | 0 | 0 |

새 백엔드 시험 66건은 mvr에서 두 번 모두 통과했습니다. 응답 유실 시험도 요청한 7건과 대조군 2건, 화면 확인 7건이 통과했습니다. 1366×768과 1920×1080에서 빈 이름, 프로젝트·학습·재평가·폴더·사진·실시간 검사의 확인 중과 응답 없음, 스냅샷 알림 두 개를 보았습니다. 작은 화면에서도 검사 안내와 시작 단추가 함께 보이고 알림은 서랍과 겹치지 않았습니다.

mvr에서 API·웹 자료형과 도우미 목록 생성기를 실행했고 TypeScript 검사와 ESLint를 통과했습니다. Prettier는 합칠 때 다른 가지의 파일로 교체할 `unknownOutcome.ts` 한 곳에서 형식 차이가 났습니다. 전체 백엔드 시험은 통합 뒤 진행합니다. 실행한 시험·서버·측정 프로세스가 모두 종료된 것을 확인하고 개발 서버 작업 폴더를 정리했습니다.

**사용할 때 주의할 점**

프로젝트·학습·재평가·검사 요청 번호는 해당 화면에만 남습니다. 화면을 떠나거나 새로 고친 뒤 다시 누르면 두 건이 생길 수 있으니 먼저 목록을 확인하십시오. 보관 범위를 벗어난 비교 번호도 새 작업을 시작합니다. 처리 시간·업그레이드 점검·특징 계산에는 같은 대상에서 바꿀 입력값이 없습니다. 한 서버 프로세스 안에서 같은 번호의 요청을 차례로 처리합니다. `GET /inspections?idempotencyKey=…`는 첫 접수가 끝날 때까지 질의마다 스레드 하나를 쓰며 한 번 누르면 최대 네 번 질의합니다.

<details>
<summary>남은 실패와 오류</summary>

- mvr `test_line_queue_keeps_a_single_reason`의 메모리 DB에 `good_unsupported`가 등록되지 않았습니다. 확인 대기열은 수정 범위 밖입니다.
- mvg http ‘검사 영역: 그려 저장하면 서버가 판을 올리고 운영 모델의 자동 합격을 보류하며, 다시 평가한 결과를 확인한다’는 `good_label_waiting`, ‘처음부터 학습한 모델도 확인 비율이 100%면 불합격 사진을 모두 재검 목록에 표시한다’는 `looser_pass_rule`로 설정 변경을 거절했습니다.
- mvg pytest 두 번 모두 아래 14건이 실패했습니다. mvr에서 변경 전 백엔드(`fbdd8c03f3`)와 변경 후 백엔드를 대조했을 때도 같은 14건이 실패했습니다. 승인 항목, 판정 집계, 모델 지정과 평가 근거를 확인하는 시험입니다.

```text
backend/tests/test_assistant_approval_door_2026_12_24.py::test_every_reason_of_an_approval_tool_is_answered
backend/tests/test_crosscheck_paths.py::test_disagreement_with_a_pass_of_a_model_reject_does_not_restore_the_automatic_reject
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_the_pages_say_it_and_a_manager_designates_the_model_again[anomaly]
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py::test_the_pages_say_it_and_a_manager_designates_the_model_again[segmentation]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_preview_of_the_assistant_does_not_compare_either[detection]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[classification]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[segmentation]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one[anomaly]
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_lost_evaluation_is_not_made_from_a_photo_that_is_another_one[segmentation]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[detection]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[segmentation]
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_a_lost_evaluation_is_said_at_once[None]
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_a_lost_evaluation_is_said_at_once[0.7]
```

</details>
