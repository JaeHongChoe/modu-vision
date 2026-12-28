# 사진 방향과 시험 사진을 함께 적용한 결과

두 가지를 순서대로 합치고 공동 작업본 `b60685c470`을 반영했다. 마지막 코드 커밋은 `4d734a879`다. 다른 사람의 확인 기록과 합격 판정 경로는 공동 작업본을 따랐다.

## 먼저 볼 세 곳

- **`store.py`**에서 기존에 배정한 사진은 제자리에 두고 새 사진은 `store.draw_order` 순서로 `splits.assign`에서 한 번만 나눈다. 분류·검출·영역 분할에서 이름표가 있는 사진이 30장 미만이면 기본 학습·검증·시험 비율은 75·25·0%이고 30장부터는 70·15·15%이며, 직접 정한 시험 0%도 이때 끝난다.
- **`designation.py`**에서 시험에서 합격 후보로 나간 불량과 위치를 못 찾은 불량을 따로 세고, 모델을 고르는 검증에서 놓친 불량도 남긴다. 두 집단의 수를 더하지 않으며 어느 쪽이든 놓침이 있으면 자동 합격을 보류하고, 지정할 때 목록·현장 비교·이후 평가에 남은 놓침에도 사유를 받는다.
- **`getitune_detection.py`**에서 검출기 자체 기준으로 잰 시험 성적과 모델 선택에 쓴 검증 성적을 `detection_evaluation.json`에 함께 두고, 시험이 없으면 검증만 남긴다. 다른 기준의 성적은 `detection_evaluation_override.json`에 따로 두며 운영 모델은 지정 기록과 대조하고, 최초 지정 때 평가 파일이 없던 모델은 지정 파일을 바꾸지 않고 프로젝트에 평가를 보관한다.

## mvg pytest 52284322094에서 실패한 9건

`4ade2591e`에서 891개 파일 중 20,640건 통과, 9건 실패, 예상 실패 163건, 생략 152건이었다. 아래 여섯 파일에 이름표 순서 시험까지 더해 수정 후 `d8ae06ba1`에서 mvr 152건 통과, 실패·생략 0건을 확인했다. 마지막 코드 커밋은 그 뒤에 브라우저 시험 자료만 고쳤다.

| 시험 | 원인 | 수정 커밋 또는 근거 |
| --- | --- | --- |
| `backend/tests/test_evaluation_files_2026_12_25.py::test_a_model_from_before_this_version_says_when_its_files_were_noted[release locks closed]` | 업그레이드가 파일을 기록한 직후에 아직 끝나지 않은 방향 확인의 경고까지 사라졌다고 가정했다. | `76d2a68a44` |
| `backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else` | 공개 실행 장비에서 쓰기 제한을 벗어난 시험용 파일까지 쓸 수 있었다. | 기존 문제. 시험 파일은 두 공동 작업본과 같다. mvg 52248647518과 단일 프로세스 52298536827에서도 같은 실패, mvr에서 두 공동 작업본과 수정본 모두 통과 |
| `backend/tests/test_may_inspect_2026_12_25.py::test_unreadable_evaluation_advises_review_and_holds_passes[detection]` | 검출 평가를 바이트로 읽는데 읽기 오류는 글자로 읽는 경로에만 걸려 있었다. | `05daaac656` |
| `backend/tests/test_may_inspect_2026_12_25.py::test_unreadable_evaluation_advises_review_and_holds_passes[segmentation]` | 영역 평가의 읽기 오류가 실제 판독 경로에 닿지 않았고 손상된 근거를 낮은 성능으로 기대했다. | `05daaac656` |
| `backend/tests/test_home_retrain.py::test_segmentation_follows_the_result_screen[saved5-False]` | 내용이 빠진 영역 행을 보고 재학습이 불필요하다고 단정하는 시험이었다. | `05daaac656` |
| `backend/tests/test_home_retrain.py::test_segmentation_follows_the_result_screen[saved6-False]` | 목록 대신 객체로 저장한 영역 평가를 보고 결과 확인을 권하지 않아도 된다고 가정했다. | `05daaac656` |
| `backend/tests/test_orientation_check_in_background_2026_12_23.py::test_a_check_that_fails_says_so_and_not_that_it_still_runs` | 검증 파일이 깨지면 공통 판독기가 먼저 알리므로 방향 확인 작업 중의 실패를 재현하지 못했다. | `76d2a68a44` |
| `backend/tests/test_detector_measurement_2026_12_23.py::test_a_measurement_of_the_operating_model_counts_only_as_the_project_recorded_it` | 지정 뒤에 점수 행 수와 어긋난 숫자를 넣어 다른 평가인지 대조하기 전에 손상으로 판정됐다. | `c5cad179e5` |
| `backend/tests/test_detector_measurement_2026_12_23.py::test_a_designation_takes_over_what_was_measured_before_it` | 지정 전에 잰 평가를 바꿀 때도 수가 서로 맞지 않아 지정 기록과 다른 평가를 따로 확인할 수 없었다. | `c5cad179e5` |

## 마지막 확인과 남은 일

- mvr에서 API 생성기 2개와 도우미 범위 생성기 1개가 모두 일치했다. 웹 타입 검사와 린트, 단위 시험 333개 파일 3,007건, 빌드가 통과했다. 실패와 생략은 0건이다.
- 새 공동 작업본을 합친 뒤 mvg browser 52299057607의 가상 브라우저 전체 109개 파일은 961건 통과, 53건 생략, 실패 0건이었다. 이후에 수정한 사진 가져오기는 실제 서버에서 확인했다.
- mvr에서 실제 서버의 영역 분할, 박스 검출, 이상 영역 찾기, 회전 박스, 첫 학습의 장수 예상, 편집기 크기, 지정과 비교 등을 확인했다. 처음 35건 통과, 2건 실패 후 실패한 2건도 각각 통과했다. 두 크기 화면 확인을 위한 별도 4건도 통과했다.
- 개발 서버에서 백엔드 전체 시험을 실행하지 않았다. 이번에 실패한 파일과 수정한 곳을 우선 확인하고 나머지 전체 시험은 공동 작업본에서 진행한다. 정확히 같은 평가인지 확인하는 후속 작업은 아래에 대조 지점만 정리했다.
- 공개 실행에서 제외된 백엔드 20개 파일은 `4d734a879`에서 mvr로 실행했다. 190건 통과, 16건 예상 실패, 실패·생략 0건이며, 그중 `test_crosscheck_explain_merge_2026_12_28.py`는 11건 통과, 예상 실패 2건이다.
- 이전 팀 서버 44개 파일을 한꺼번에 실행했을 때 실패한 10건은 관련 네 파일을 별도 서버로 재검사해 38건 통과, 1건 생략했다. 전체 실행에서만 발생했던 로그인·표시 삭제 대기의 원인은 확정하지 못했다. 마지막 수정 뒤에는 별도로 넓은 범위를 다시 돌리지 않았다.
- `4d734a879`에서 mvr로 회전 박스 시험 전체, 시험 사진의 합격 근거, 합격선을 다룬 세 파일을 실행해 65건 통과, 생략·실패 0건이었다. 회전 박스 별도 환경 1.8.0에서 CPU 학습을 포함했다.
- 연동 시험 mvg line 52301252064는 `3881328d6`에서 시작했다. 인계 시점에 실행 중이고 결과는 아직 모른다. 기다리는 로컬 명령만 종료했고 공개 실행은 취소하지 않았다. 아래 연동 명단은 이 실행 대상 중 변경 내용을 참조하는 파일이다.
- 개발 서버에서 시작한 시험·학습·화면용 서버가 모두 끝났다. 작업 폴더와 임시 폴더에서 실행 중인 프로세스는 0개였고 사용한 포트에 남은 서버도 없었다. `mvr --drop`으로 서버의 작업본을 정리했다. 화면 캡처는 저장소에 넣지 않았다.

## 사진 방향

공동 작업본 `f3a36d095`에 `1f7a000df`를 합쳤다. 병합 커밋은 `761fa9585`다. 그림을 읽는 순서가 달랐던 학습·평가를 구분하고, 예전 모델은 서버가 시작하거나 프로젝트를 열 때 뒤에서 확인한다. 평가만 틀린 경우와 학습부터 다시 해야 하는 경우를 구분한다.

- 충돌 28개 파일 55곳을 대조했다. 이전 설명 기능과 두 사람 확인은 공동 작업본의 마지막 판정 경로를 유지했다. 권한·설정 변경 기록은 설명 열람 같은 일반 기록보다 오래 보존한다.
- 자동 탐색과 일반 평가 모두 학습 당시 목록으로 검사한다. 원본 그대로인 사진은 해시로, 방향을 바꾸거나 가린 사진은 보관한 원본에서 다시 만든 화소로 대조한다. 다른 모델의 파일이나 평가 시점이 다른 확인 결과는 쓰지 않는다.
- 시작 전 예상, 설정 점검, 학습 시작, 후보 시험 네 곳이 같은 방식으로 승인 여부를 묻는다. 검출 모델을 처음부터 학습할 때의 주의 문장과 회전 박스 파일의 별도 승인 안내를 남겼다.
- 회전 박스 파일은 관리 화면과 명령이 같은 목록을 읽는다. 선택 파일이므로 필수 파일 수에는 넣지 않았다. 서버가 지정한 경로의 파일만 승인하며 일반 설치 폴더로 올리는 단추는 제공하지 않는다.
- 운영 지정은 잠그기 전에 파일을 대조하고, 잠근 뒤 현장 비교의 유효성을 확인한다. 평가 근거가 불확실하면 모델이 내린 자동 합격만 보류한다. 사람이 내린 답은 그대로 둔다.
- 방향 확인이 끝나기 전에는 갱신 이후 첫 알림과 합격 사본 대조를 미룬다. 세 건의 모델 합격으로 검사했다. 이때 만든 변화 감지 기준은 확인이 끝나면 다시 만든다. 그 사이에 다른 모델을 지정했거나 사람이 기준을 다시 만들었다면 덮어쓰지 않는다.
- 모델 목록과 초기 화면에서 위치 평가 파일을 읽지 못하면 결과 확인을 권한다. 모델이 놓친 불량 수가 가려지면 0으로 다루지 않는다. 보고서는 학습 후 변경을 먼저 읽고, 방향 미확인 수치를 현재 성능으로 설명하지 않는다.
- API 두 종류와 도우미 범위는 개발 서버에서 생성했다. 병합 뒤 사라진 공동 작업본 18줄은 회전 박스 사유 추가, 표지 문장 결합, 시작 확인 호출 교체, 가져오기와 지정 창 표시 조건 변경이다. 이름 중복은 없고 사라진 문구 4개의 남은 참조는 0곳이다. 예상 실패는 병합에서 변동 없고 회전 박스 승인 목록을 연결한 뒤 엄격한 예상 실패 1곳을 해제했다. 별도 학습 환경이 필요한 시험의 조건부 생략 1곳이 추가됐다.

### 처음 확인한 문제

- mvg web 52234910860에서 양쪽 부모가 각각 통과한 타입 검사가 합친 뒤 실패했다. 후보 시험의 기존 거절 사유와 확인란에 같은 이름이 붙었고 확인란이 옛 속성을 사용했다. 서식 3곳과 빌드도 실패했다. 단위 시험은 2,968건 통과했으나 단계 자체는 실패로 표시됐다.
- mvr에서 첫 방향 시험 231건 통과, 58건 실패. 실패한 두 파일은 공동 작업본에 없었다. 가지 끝의 두 파일과 회전 박스 시험은 253건 통과, 1건 생략했다. 정리 플러그인을 끈 두 파일은 172건 통과, 같은 58건 실패였다. 모형 자료를 현재 모델 설명 형식과 해시, 마스크 경로, 프로젝트 경로에 맞추고 바뀐 사진은 사진명과 오류 코드까지 검사한다.
- mvg web 52236021914에서 타입 검사·린트·단위 시험·빌드가 모두 통과했다.
- mvr에서 방향 두 파일, 위치 모델 거절, 사전 학습 목록과 회전 박스 파일을 함께 실행했다. 300건 통과, 4건 실패였다. 정리 플러그인을 끄고 실패한 두 파일을 다시 실행해 38건 통과, 같은 4건 실패를 확인했다. 도우미 시험의 재평가 자료에 모델과 목록을 넣고 회전 박스 시험에 검출기와 평가 사진 수를 넣었다.
- mvr에서 실제 회전 박스 시험이 공동 작업본에서도 1건 실패했다. 한 차례 학습으로는 불량이 든 사진을 충분히 찾지 못해 승인 뒤에도 지정할 수 없었다. 작업 가지에서는 같은 시험과 승인 시험 2건이 통과했다. 승인 시험 2건은 공동 작업본에 없었다.
- 원본으로 바꿔치기한 사본의 해시가 맞아도 방향 표시가 남으면 거절한다. 입력 영역을 가린 경우와 가리지 않은 경우를 함께 검사한다.
- 반대쪽에서 본 사라진 35줄은 목록의 입력 대조, 지정과 거절 사유, 표지·예상·확인 안내와 설명 열람 순서다. 공동 작업본의 보관 목록 대조, 지정 사유와 보기 전용 권한 검사에 각각 반영했다.
- mvr에서 회전 박스·현장 근거·뒤에서 확인하는 시험은 88건 통과, 2건 실패였다. 처음 실패한 현장 근거 시험은 공동 작업본에 없고 작업 가지에서 1건 통과했다. 정리 플러그인을 끈 병합본에서도 1건 실패했다. 사진별 건수와 과제 종류를 넣어 검사 성능을 먼저 확인한 뒤 보류 사유를 시험했다.
- 같은 실행의 실제 회전 박스 시험은 5회 학습에 0.01 기준으로 불량 사진 22장 중 20장에서 찾았으나 박스 수가 한도를 넘어 거절됐다. 개발 서버에서 다른 작업과 함께 실행한 합성 사진 시험이다. 시험 프로젝트의 기준을 0.02로 바꾸고 기존 승인 전 거절, 승인 뒤 지정, 폴더 검사, 외부 추론 단계를 모두 확인했다. 제품 기준과 박스 한도는 바꾸지 않았다. mvr에서 정리 플러그인을 끄고 회전 박스, 현장 근거와 모델 입력 방향 세 파일을 실행해 286건 통과했다. 회전 박스는 별도 1.8.0 환경에서 CPU로 실행했다.
- 개발 서버에 이미 있는 회전 박스 파일의 위치를 찾을 때 데모의 같은 이름 파일 경로도 검색 결과에 나왔다. 데모 파일을 열거나 이용하지 않았고 서비스에 접속하지 않았다. 독립된 품질 시험용 파일을 사용했다.

### 화면에서 본 것

개발 서버의 브라우저에서 1366×768과 1920×1080 두 크기로 가상 프로젝트 화면을 열었다.

- 방향 확인 중, 학습 사진 12장의 방향이 달랐던 경우, 평가 사진 3장의 방향이 달랐던 경우를 구분했다. 결과 상단의 주의 문장이 먼저 보였다. 평가가 확인되지 않으면 기존 표와 제목은 이전 기록이라고 표시하고, 현재 놓친 수와 검사량은 감춘다. 학습만 달랐으면 놓친 수를 그대로 보여 준다.
- 지정 창은 세 경우 모두 사유 입력란과 단추가 보였다. 확인 중에는 미측정으로, 학습 사진만 달랐으면 시험·검증 수와 새 학습 안내로 표시됐다. 기존 운영 모델과 후보가 모두 확인 중인 경우 문장이 길지만 작은 화면에서도 단추까지 보였다.
- 모델 목록에서 확인 중인 두 모델은 시험과 검증 장수만 보였다. 학습 사진만 영향을 받았을 때는 평가값을 표시한다. 보기 전용 결과에는 학습 안내와 평가값이 있고 다시 평가 단추가 없었다.
- 설정해서 학습과 후보 시험에서 회전 박스 모델을 골랐다. 시작 뒤 승인 전 제한 안내가 나오고 확인란이 비어 있었다. 운영 현황의 변화 감지는 가상 정상 상태의 기준선과 최근 사진 200장 막대가 겹치지 않았다.
- 결과에서 방향 확인 안내와 동시에 현장 확인만 더 하면 자동 합격이 열린다는 문장이 보였다. 보류 중인 세 경우 모두 그 예상과 검사량을 줄일 방법을 제시하지 않도록 고쳤다.

### 합친 뒤 다시 확인

- mvr에서 앞의 회전 박스, 현장 근거, 모델 입력 방향 세 파일과 함께 범위를 이룬 나머지 18개 파일은 565건 통과했다. 실패·생략은 없었다. 공개 시험에서 빠지는 입력 방향 검토 파일도 포함했다.
- mvr에서 API 두 종류와 도우미 범위 생성기를 각각 `--check`로 확인했다. 세 결과가 일치했다.
- mvr Playwright에서 방향, 회전 박스, 설명, 폴더 선택, 학습 곡선 다섯 파일을 실행해 36건 통과했다. 이 중 세 건은 보류 중인 모델에 현장 확인만 마치면 열린다는 문장이 남지 않는지 접힌 상태와 펼친 상태에서 확인한다.
- mvr 팀 서버를 따로 띄워 관리의 사전 학습 파일 화면을 확인했다. 임시 Playwright 1건 통과. 두 크기에서 회전 박스 카드에 미설치 상태와 서버 지정 위치 안내가 나왔고, 긴 배포 주소는 줄이 바뀌었다. 이 카드에는 파일 올리기가 없었다.
- 기록된 설정 보기에서 학습 곡선을 펼쳤다. 작은 화면은 그래프가 두 열, 큰 화면은 세 열이었다. 보류 중인 결과에서 예상 안내가 사라진 것을 다시 확인했다. 이때 가상 화면이 서버와 다르게 판정 기준 미리 보기를 열어 놓아 실제 응답의 방향 확인 안내에 맞췄다.
- mvr 웹 타입 검사, 린트, 단위 시험 328개 파일 2,968건과 빌드 통과. 미리 보기의 가상 응답을 수정한 뒤 다시 빌드하고 Playwright 방향·설명 두 파일 14건이 통과했다.
- mvg browser 52236696765에서 가상 서버 브라우저 69개 파일 575건 통과, 48건 생략. 확대된 검색에서 추가된 폴더 선택은 위 mvr 36건에 포함했다.

## 시험 사진과 판정 기준

방향 작업 끝 `3f168a90b`에 `5adefef90`를 합쳤다. 병합 커밋은 `ff691d852`다. 충돌 46개 파일 97곳을 대조했다.

- 합친 뒤 양쪽에서 사라진 줄은 각각 61줄과 58줄이다. 배정 순서와 호출, 기존 사진 이름표, 보고서·예시 표시, 지정·검사 거절, 설명 문구가 바뀌었다. 파일을 읽을 수 없을 때 보류하는 조건과 두 사람 확인은 공동 작업본을 따랐다.
- 이름 중복은 없고 사라진 문구 6개의 남은 참조는 0곳이다. 엄격한 예상 실패 4곳은 D8·D21로 그대로다. 빠른 분류용 별도 환경과 검출 학습 환경이 없을 때 생략하는 곳이 하나씩 추가됐다.
- `splits.assign`이 사진을 배정한다. `store.draw_order`를 사용하고 처음 가져올 때 생긴 임시 번호 대신 파일 내용으로 순서를 정한다. 이전 학습의 자리는 보존하고, 같은 파일·화소·부품 키는 함께 둔다. 한 묶음의 기존 배정이 충돌하면 학습을 막는다.
- 분류·검출·영역 분할에서 30장 미만은 기본 75·25·0%, 30장부터는 70·15·15%다. 직접 둔 시험 0%도 30장에서 끝난다. 이상 탐지는 불량을 학습에 넣지 않는다. 학습에 쓴 양품을 불량으로 고쳐도 시험으로 넘어가지 않는다.
- 사진 화면의 평가 예상과 학습 전 시험 불량 예상은 같은 배정에서 계산한다. 사용 판단의 장수 하한은 `model_use.MIN_COMPARED`다. 검증만으로 자동 합격 조건을 채우지 않는다. 시험·검증 어느 쪽이든 놓친 불량이 있으면 보류한다.
- 영역 분할에서 사람에게 보낸 재검은 자동 합격으로 나간 불량에 넣지 않는다. 위치를 충분히 찾았는지는 별도 검사 거절 기준으로 두 집단 모두 확인한다. 결과 제목 아래의 10% 겹침 기준은 검사 코드에서 웹으로 생성한다. 놓친 기록은 잘 찾은 예에서 제외한다.
- 검출기의 장수·불량 수는 시험 점수와 검증 점수 각각에 대조한다. 영역의 표시 적중 수는 해당 집단, 검증의 합격 근거는 검증 사진과 대조한다. 모델 파일을 확인하기 전에는 시험 장수로 판정을 열지 않는다.
- 검출 프로젝트의 판정 기준이 달라졌다면 같은 사진을 같은 모델로 다시 측정한 경우만 인정한다. 갱신 직후 해당 기록이 없으면 ‘이 기준에서 측정하지 않음’이 나온다. 결과를 한 번 열거나 기준을 저장하면 측정한다.
- 지정 전에 파일을 읽고, 지정 기록을 쓰는 동안 현장 비교와 사용 조건을 다시 본다. 운영 중 자동 합격 가능 여부는 `model_criterion`, 보류 사유는 `held_reason`, 위치 거절은 `with_refusal`과 `inspection_refusal`에 맡긴다.
- 분류에서는 세 번째 이름표와 초기 파일 유무에 따른 공동 작업본의 구체적인 보류 사유를 유지했다. 합격선을 정할 수 없는 학습 방법에는 학습 전후에 가능한 방법을 안내한다. 새 판정 기준이 없을 때 불량 사진 수만 늘리라고 하지 않는다.

### 다음 확인에서 대조할 곳

평가를 어떤 기록으로 식별할지 바꾸는 후속 작업은 시작하지 않았다. 지금 상태와 대조하는 곳은 다음과 같다.

- **학습·평가 당시의 사진, 방향과 검사 영역** `model_manifests.freeze / recorded_photos / compared / prove / prove_inputs / prove_originals / frozen_difference / model_state / evaluation_labels / changes`, `evaluation_orientation._manifest / _recorded / _answers / stands`, `automatic_training.evaluation_rows / rows_after_a_move`
- **학습 종료·평가 시점의 파일과 지금 모델** `routes.record_training_files / record_training / _evaluate / _evaluate_classes`, `model_files.measured / digests / bundle`, `model_binding.note_training / evaluation_files / fingerprint / matches / unchanged / pass_stop`, `training_options._saved_results / recorded_role_state`
- **평가 작업과 결과 캐시** `evaluation_jobs.evaluated / basis / kept / keep`, `stored_results.row / file / detector / _marks`, `result_agreement.check`, `listed_use._version / read / fill`
- **다른 기준의 검출 결과, 모델 파일과 사진 목록** `Detector.identity / _read_evaluation / unchanged / measurement / _usable / recorded_evaluation / saved_evaluation / evaluation_rows`, `model_binding.threshold_evaluation / note_measurement / _measurement`, `localization_gate._recorded_evaluation / recorded_refusal / with_refusal / inspection_refusal / policy`
- **현재 이름표·판정 기준·미해결 놓침** `classification_assessment.read`, `classification_gate.policy / unlearned_defect`, `missed_evidence.keep_misses`, `designation._segmentation_evaluation / _at_criterion_in_use / _test_or_validation / stored_pass_facts / model_criterion / operating_criterion`, `field_learning.comparison_stands`, `inspection_region.pass_context`
- **목록·첫 화면·결과·보고서·운영** `model_use.listed / display / from_evaluation`, `listed_use._dense`, `home_summary`, `later_results`, `report_tables.model_rows / rows_for_model`, `report_cover._unproven_model`, `routing_forecast`, `pass_progress.conditions`, `field_evidence`, `pass_stops`, `line_inference`, `notice_follow`, `live_copies`, `drift_reference`

### 병합 직후의 확인

- mvr 분할 관련 9개 파일에서 252건 통과, 17건 실패. 공동 작업본에 있는 시험은 5건 통과, 분할 가지에서는 21건 통과였다. 정리 플러그인을 끈 병합본은 4건 통과, 같은 17건 실패였다. 장수 대조와 시험 자료의 파일 기록, 분류 보류 사유를 고쳤다. 이 과정에서 잘못 바뀐 안내 문구 시험의 문법 오류로 1개 파일 수집이 중단돼 고치고 다시 실행했다.
- mvr 웹 타입 검사 오류 3건, 서식 오류 3곳, 단위 시험 2,984건 통과와 2건 실패. 공동 작업본에서 해당 파일 중 11건 통과, 분할 가지에서 13건 통과. 처음에는 분할 가지의 일부 폴더를 빼고 실행해 설명서 시험 1건 실패와 12건 통과였고, 전부 복원해 다시 실행했다. 생성기 세 개로 다시 쓰고 기존 안내 함수의 인수와 문장을 맞췄다.
- mvr 웹에서 실패한 시험은 `src/screens/result/PassEvidence.test.ts > 자동 합격 예외를 허용하지 않는 이유와 해결 경로를 설정에도 표시한다`, `src/screens/train/PassLineNote.test.tsx > 합격선을 정할 수 없는 모델의 학습 전 안내 > 양품 이름표가 있는 여러 종류 분류에서 학습 계획과 모델 목록이 같은 사실을 알린다`, 일부 폴더가 없었던 실행의 `src/manualPhrases.test.ts > 설명서에 인용한 화면 문구 > 서버가 보이는 문구는 그 서버 파일에 있다`다.
- mvr에서 수정 뒤 실패했던 경우와 경계 시험 39건 통과. 학습 종료 시 검출기의 성공 여부를 가릴 때 시험 사진의 위치 적중을 섞던 곳도 찾았다. `finished_model._detection`은 검증 사진의 위치 적중 수만 사용한다. 후보는 학습을 마칠 때 시험 사진을 아예 채점하지 않는다. 두 집단의 적중 수가 반대일 때와 후보일 때를 따로 시험한다.
- mvr 웹 타입 검사·린트·단위 시험 331개 파일 2,986건·빌드 통과. 코드 묶음 크기 경고가 있었다. mvg assistant 52241698912에서 방향 병합 뒤 46건 통과, 0건 생략했다.

### 다시 본 화면

개발 서버에서 1366×768과 1920×1080으로 찍은 화면을 각각 원래 크기로 확인했다.

- 별도 팀 서버에서 처음에는 일반 분류를 만들어 `e2e-team/mg-eval-screen.spec.ts › before a first training` 1건이 양품·불량 전용 안내를 찾지 못했다. 양품·불량으로 명시한 뒤 1건 통과했다. 두 번 모두 직접 만든 시험용 화면 점검이며 저장소에 넣지 않았다.
- 합성 사진 29장 중 양품 14장, 불량 15장일 때 검증은 양품·불량 각 4장, 시험 불량은 0장이다. 31장 중 양품 14장, 불량 17장일 때 시험은 양품 0장, 불량 2장이다. 양품을 먼저 넣어 자리가 정해진 뒤 불량 사진을 넣었다. 양품을 임의로 시험으로 옮기지 않았다. 사진과 이름표, 학습 시작, 서버의 예상 장수가 일치했다.
- 학습 시작에서 학습·검증·시험 비율 정하기를 누르면 분할 설정의 첫 입력란에 초점이 왔다. 29장에서는 기본 75·25·0%, 31장에서는 70·15·15%로 보였다. 29장에서 시험 0%와 200장 예상이 함께 나와 필요한 수는 30장 이후의 비율로 계산했다고 명시했다.
- 가상 프로젝트에서 양품·불량 분류는 시험 불량 7장 중 1장 놓침, 이상 영역은 8장 중 7장 검출이 표와 맞았다. 검출은 위치를 못 찾은 3장과 합격으로 보낸 불량 0장을 구분했다. 검증은 독립 시험 근거로 인정하지 않는다는 설명이 두 크기에서 전부 보였다.
- 영역 분할은 12장 중 10장에서 찾았을 때와 19개 중 1개만 찾았을 때 모두 바로 아래에 10% 기준이 보였다. 후자에는 빨간 경고와 검사하지 말라는 문장이 나왔다. 가상 서버의 검사량 예시 일부는 과제별 실제 사진 수와 별개로 분류 예시 40장으로 계산하므로 실측 검증에는 쓰지 않았다.
- 방향 확인 중인 결과에서도 이전 기록과 현재 판단이 구분됐다. 지정 창에서 시험·검증 놓침과 사유 입력, 작은 화면에서 취소·지정 단추까지 보였다. 고급 학습의 모델 카드와 후보 시험의 빈 목록, 첫날 기준 맞춤의 전후 값, 프로젝트 자동 합격 기준의 단위와 입력란을 확인했다.

### 합격을 전제로 하는 시험 자료

- mvr에서 공개 실행 제외 16개 파일과 학습 종료 시험을 함께 실행했다. 147건 통과, 14건 예상 실패, 2건 실패였다. 합격을 전제로 한 다른 경로를 정리 플러그인 없이 확인해 4건이 더 실패했다. 공동 작업본에서는 차례로 2건과 4건이 다 통과했다. 두 작업 가지에는 해당 시험이 없었다. 처음 2건은 플러그인을 끄고도 같은 결과였다.
- 사진 입력을 확인하는 시험용 분할 함수에 이전 배정과 묶음을 받게 하고 첫 학습이라는 조건을 확인한다. 단건·폴더·라인 합격을 시험할 때 검증 사진과 별개의 시험 사진을 실제로 만들어 보관한다. 다른 경우에는 예전과 똑같이 검증 사진만 둔다. 합격과 보류를 확인하던 문장은 모두 유지했다. mvr에서 여섯 건이 통과했다.

### 추가로 확인한 연결 지점

- mvg pytest 52242938599는 분할 병합 직후 백엔드 47개 파일에서 1,622건 통과, 25건 실패, 2건 예상 실패, 9건 생략이었다. 16건은 mvr에서 확인한 17건과 같았다. 나머지 1건은 별도 검출 학습 환경이 필요한 경우다.
- 추가된 실패 9건 중 여섯 건은 사진 순서를 바꿔 넣었을 때의 배정이다. 이 시험은 공동 작업본에서 6건 통과, 분할 가지에는 없다. 파일 내용을 순서의 기준으로 쓰는 변경 뒤 mvr에서 해결했다. 나머지 셋은 이상 탐지 학습 환경이 없는 공개 실행에서 프로젝트 만들기가 막혔다. 공동 작업본에 이 시험이 없고, 분할 가지에서는 이상 탐지 설치를 묻지 않아 mvr에서 두 과제 6건이 통과했다. 설치를 확인하는 공동 작업본의 규칙은 두었다. 배정 시험에서 프로젝트를 만드는 동안만 이상 탐지 환경이 준비됐다고 답한다.
- 시작 시 한 프로젝트의 평가 읽기가 실패해도 다른 프로젝트의 합격 정책을 확인하는 시험은 공동 작업본에서 1건 통과, 두 가지에는 없었다. mvr에서 정리 플러그인을 끈 결과 27건 통과, 이 1건 실패였다. 단건·폴더·라인에서 검사 영역만 바뀐 경우를 포함한 세 과제의 보류 사유 27건은 전부 통과했다. 시작 시 전달하는 앱을 시험 함수에서도 전달하도록 고쳤다. mvr에서 사진 순서·분할·시작을 정리 플러그인 없이 함께 확인해 14건 통과했다.
- mvr 웹 타입 검사·린트·단위 시험 331개 파일 2,987건·빌드 통과. 방향 병합 뒤 마지막 가상 응답 시험에 남아 있던 서식 1곳도 정리했다.
- S444 b의 지정 창은 표와 설명만 스크롤한다. 사유의 이름과 입력란, 입력 길이를 알리는 문장, 취소와 지정 단추를 아래에 붙였다. 필수 사유를 적기 전에는 지정할 수 없고 안내 단추를 누르면 입력란으로 간다. 첫 화면 시험에서는 자료형 오류 네 건으로 웹 서버가 시작되지 않았다. 크기를 숫자 쌍으로 고정하고 거절 사유를 읽은 다음에 예측 문장을 만든다.
- mvr의 `e2e-http/oriented.spec.ts › 회전 박스: 그리고 돌리고 머리 방향을 정하고, 내보내고, 학습해 축 정렬 크롭까지`는 공동 작업본에서 지정 창의 사전 학습 안내가 빠져 1건 실패했다. 방향 가지는 1건 통과, 분할 가지에서는 검증으로 예상한 결과가 시험으로 나와 1건 실패했다. 사전 학습 자체를 지원하지 않는 회전 모델과 지정 승인이 있는 회전 모델을 구별한다. 예측치보다 앞에 사람이 확인하는 이유를 표시하고, 독립 시험 사진 수와 그 명칭을 대조한다.

- mvr 가상 브라우저에서 지정·방향·회전 모델 3개 파일 21건 통과. 1366×768과 1920×1080에서 처음 지정과 교체, 방향 확인 중인 모델과 학습을 다시 해야 하는 모델을 확인했다. 두 크기 모두 사유 이름과 입력란 아래 테두리, 단추가 가려지지 않았다. 입력란의 파란 초점 테두리도 보였다. 설명을 펼쳐 아래로 내려도 사유를 바로 입력할 수 있었다.
- 펼친 설명에 ‘평가 사진의 불량을 놓치지 않았습니다’가 있던 곳에서 확인한 불량 사진과 판정이 실제로 있어야 이 문장이 나오게 고쳤다. 방향 확인 중 두 크기 모두 해당 문장이 사라진 것을 다시 보았다. 29장과 31장 팀 서버 시험도 다시 1건 통과했다. 예상의 기준이 되는 비율과 시험 사진이라고 적은 문장이 각각 보였다.
- 개발 서버에서 임시 브라우저 시험으로 같은 회전 박스의 편집부터 학습·판정·지정 창까지 1건이 통과했다. 실험용 모델의 지정 창에서 자동 합격이 열리지 않는 이유와 사전 학습을 지원하지 않는다는 설명이 장수 앞에 나왔다. 학습 27장, 검증 6장, 시험 6장이었다.
- 이 화면의 시험 불량 놓침은 0장, 검증에서 놓친 사진은 1장이었다. 그런데 경고에서 0장만 설명했다. 지정할 모델의 검증에서 불량 또는 위치를 놓친 장수는 합격으로 보낸 장수와 별도로 기록한다. 기록이 여럿이면 더하지 않고 가장 큰 수를 쓴다. mvr 공동 작업본의 경고 집계 21건 통과, 두 작업 가지에는 이 시험이 없고 병합본에서 정리 플러그인을 끄면 21건 통과, 추가된 네 경로가 실패했다.

## 넓혀서 확인한 곳

- 함수 이름과 호출, 저장 항목, 사유, 주소, 화면 문구를 시험 폴더에서 다시 찾았다. mvg pytest 52248647518은 `69d77ac8e`에서 백엔드 857개 파일, 19,717건 통과, 123건 실패, 149건 예상 실패, 155건 생략이었다. 여섯 묶음이 모두 끝났다. 시험 파일 목록에는 `test_one_verdict_at_every_exit.py` 전체도 포함했다.
- mvr 가상 브라우저 106개 파일은 945건 통과, 53건 생략, 실패 0건이었다. mvr 팀 브라우저 44개 파일을 이어서 실행했을 때는 167건 통과, 3건 생략, 10건 실패였다.
- 박스 수정 요청은 검출 결과에서 검증 사진을 찾아 열던 시험이었다. 시험 사진으로 확인하고 다른 사람의 확정 전후에 반영된 장수와 두 사람의 기록을 검사한다. 공동 작업본에서는 박스·마스크와 표시 삭제, 다른 탭 로그인 7건이 따로 실행하면 통과했다. 두 평가 가지에는 이 세 파일이 없다.
- 백엔드에서 별도 담당 사례와 먼저 대조한 사례를 제외하고 새로 생긴 실패를 추렸다. mvr 공동 작업본에서 해당 함수 전체 76건 통과, 14건 예상 실패였다. 방향과 분할 가지에는 검출 보고서·변화 감시 시험 두 건만 있어 각각 2건 통과했다.
- 회전 사진의 파일 픽셀 해시와 화면 픽셀 해시를 같은 방향으로 읽는다. 평가표와 중복 사진 확인이 한 번 디코딩한 사진으로 일치했다. 전에 기록된 픽셀 해시를 일괄 변환하지는 않았다.
- `v2/upright`는 학습 기록이 가리키는 실제 파일이므로 백업한다. 끝나지 않은 확인의 메모 `photo-orientation.jsonl`은 복원한 원본으로 다시 확인한다. 예전 학습 파일 `best_model.pt`는 모델 폴더와 함께 이미 보관된다.
- 배정된 사진을 후보 학습과 학습 목록 확인에서 다시 물으면 정해진 자리를 유지하게 시험 자료를 바꿨다. 회전 박스가 자동 합격에서 제외되는 이유를 현장 근거 안내 목록에 넣었다. 놓침 기록을 읽는 곳과 양품 이름을 묻는 곳의 명단도 대조했다.
- 분류의 별도 시험 사진과 검출·영역 분할·이상 탐지의 검증 사진을 구분해 합격 경로를 시험했다. 검출·영역 분할의 약한 모델은 검증 사진과 따로 40장 불량, 5장 양품으로 시험했다. 강한 모델의 합격과 약한 모델의 차단 조건은 그대로 두었다.
- 검증에서 놓친 불량이 시험에서 한 장도 없을 때도 검증의 더 엄격한 경고를 유지하고 그 수가 검증 사진에서 왔다고 표시한다. 두 집단의 수를 합치지 않는다.
- mvr 정리 플러그인 없이 병합본에서 82건 통과, 14건 예상 실패, 1건 실패였다. 예전 학습 파일을 둔 방향 확인 시험에서 학습 방향까지 알 수 없었다. 평가와 학습 중 한 기록씩 없어질 때마다 합격 사본이 재검으로 바뀌는지 확인하게 했다.
- mvr에서 방향 기록 두 종류와 모델 사용 판단, 프로젝트 시작, 백업 명단, 설치 서비스의 쓰기 제한을 정리 플러그인 없이 다시 확인해 72건 통과했다. 서비스의 쓰기 제한 시험은 공개 실행에서만 실패했다.
- 수정한 회전 박스의 지정 창을 mvr의 임시 브라우저 시험으로 다시 확인해 1건 통과했다. 1920×1080에서는 검증 사진 중 적어도 1장에서 불량 또는 위치를 놓쳤다는 설명과 별도로 시험 6장 중 위치를 못 찾은 1장, 합격으로 본 불량 0장이 표시됐다. 1366×768에서는 설명을 내려 보고도 지정 사유·취소·지정 단추가 전부 보였다.
- mvr에서 새 팀 서버로 네 파일을 다시 실행해 38건 통과, 1건 생략했다. 박스 수정 외의 로그인·사용자 역할·표시 삭제 시험은 바꾸지 않았다. 한 서버에서 44개 파일을 연이어 실행했을 때만 나타난 실패의 원인은 확정하지 못했다.
- `dd48a0746`에서 mvr 타입 검사·린트·단위 시험 331개 파일 2,987건·빌드와 생성기 세 개의 대조가 모두 통과했다. 별도 회전 박스 1.8.0 환경의 CPU 학습을 포함한 `test_v2_oriented.py`, `test_certifying_cohort_2026_12_22.py`, `test_pass_line_2026_12_23.py` 65건이 통과했다.
- 같은 커밋에서 공개 실행 제외 16개 파일은 mvr로 따로 실행했다. 123건 통과, 14건 예상 실패, 실패·생략은 0건이다.

### 실제 서버 브라우저와 합격 안내

- mvr 실제 서버 브라우저 12개 파일에서 54건 통과, 10건 실패였다. 같은 10건을 공동 작업본에서 실행해 모두 통과했다. 두 평가 가지에 있는 고급 학습은 방향 가지에서 통과했고 분할 가지에서는 병합본과 같이 빠른 분류의 설정이 고정됐다는 설명이 없었다. 나머지 실패한 시험 파일은 두 가지에 없었다.
- 첫 학습 뒤에는 비율만 설정할 수 있던 모델의 입력란도 고정된다. 바꿀 수 있는 설정이 없으므로 설정이 고정됐다고 표시하고 첫 학습의 비율을 유지하는 까닭을 설명한다.
- 시험 사진의 평가 근거 안내가 늦게 도착해도 판정 카드가 움직이지 않게 그 아래에 둔다. 합격선을 정하지 못하는 모델에서는 사진을 더 모으면 합격을 열 수 있다는 안내를 결과와 표지에서 뺐다. 검증 불량 사진을 비교한 수와 독립 시험에서 필요한 장수의 차이도 적었다.
- mvr 화면 확인을 겸한 9건 중 7건 통과, 2건 실패였다. 1366×768과 1920×1080에서 표와 판정 카드의 오분류 2장, 놓친 불량 0장이 구분되고, 지정 사유 앞의 펼침 단추에 초점을 옮기면 파란 테두리가 보였다. 필수 사유와 단추는 늘 보인다. 이름표가 셋인 보고서의 표지에 시험 9장 중 양품 3장, 불량 6장, 재검률 33.3%와 합격선을 정할 수 없는 이유가 보였다. 불량 사진 30장을 모으라는 잘못된 안내가 없어졌다.
- 사진 위치를 확인할 때 양품이 15장에서 20장으로 늘면 한 줄에 여섯 장인 사진 목록에 한 줄이 더 생겼다. 1280×860의 전후 화면에서 위쪽 평가 안내는 그대로였다. 평가 안내의 영향만 비교하려고 전체 30장은 유지하고 양품이 13장에서 18장으로 변하게 했다. 같은 사진의 세로 위치, 이름표 변경 5회, 예상값을 다시 읽는 간격과 안내 문구의 대조는 모두 유지했다.
- 진행 안내의 가상 학습에도 당시의 시험 사진별 판정과 검증 점수를 분리했다. 양품 합격 후보가 하나도 없을 때 검사 부적합이 우선하므로 확인할 양이 줄지 않는 경우는 합격 후보가 있고 표본으로 100% 확인하도록 했다. 예상 비율까지 대조한다.

### 안내와 사진 위치를 다시 확인한 결과

- mvr에서 운영 변경·표본 확인, 합격 조건, 사진 예상, 고급 학습 다섯 파일은 6건 통과, 1건 실패였다. 화면에 표시되는 조건의 수, 같은 값의 적용·중단, 고정 설정 안내는 다시 통과했다.
- 1280×860에서 줄 수를 고정한 뒤에도 이름표 입력 전후 세로 위치가 1/64화소 달랐다. 개발 서버의 공동 사용 중 브라우저가 보고한 값이다. 요구한 두 크기로 같은 좌표 대조를 각각 실행했다. 같은 좌표여야 한다는 조건은 유지했다.
- mvr에서 사진과 이름표, 결과 확인 두 화면을 1366×768과 1920×1080으로 다시 확인해 4건 통과했다. 사진 38장 중 이름표를 붙인 사진이 30장에서 35장으로 늘고, 불량 2장과 양품 2장으로 평가할 때 불량이 5장에 못 미친다는 주의 문구와 사진 위치가 유지됐다. 판정표는 검증 불량 8장 중 오분류 2장과 합격으로 보낸 불량 0장을 구분했다. 자동 합격에 필요한 시험 불량 30장에는 검증 사진을 넣지 않는다고 안내했다.
- mvr 실제 서버 여섯 파일은 44건 통과, 1건 실패였다. 사진과 이름표, 결과의 카드 위치, 지정 창, 보고서, 세 이름표의 안내가 모두 통과했다. 재검 예상량의 연결이 끊긴 뒤 다시 시도해 응답을 받자 근거 보기 단추가 84.5화소 아래로 밀렸다. 개발 서버의 공동 사용 중 재현했다.
- mvr의 빠른 분류 설정 화면 시험은 후보 선택과 첫 학습 뒤 설정 확인까지 1건 통과했다. 1366×768과 1920×1080에서 설정 고정 문장과 첫 학습 때의 분할을 유지한다는 이유가 함께 나왔다. 독립 시험 불량 24장, 최소 30장의 안내와 시작 전 점검 단추도 가려지지 않았다.
- 위 재시도 시험은 공동 작업본과 방향 가지에서는 각각 1건 통과, 분할 가지에서 72.5화소 이동해 1건 실패했다. mvr에서 자동 합격 카드 뒤로 저장 평가 안내를 옮겨 1건 통과했다. 두 크기 모두 근거 보기 단추 앞에 새 문장이 끼어들지 않았다.
- 이 화면에서 양품 8장 모두 합격 후보가 되지 않아 검사 부적합인 모델에도 현장 확인을 더 하면 자동 합격이 열린다는 문장이 보였다. 모델 사용 판단이 검사 부적합일 때 이 예상을 빼고 같은 시험에 대조문을 넣었다. mvr에서 1건 통과했고 두 크기 모두 이 문장은 사라졌다. 보류 이유와 시험 불량 0장, 최소 30장은 남았다.
- `ed811f4ca`에서 mvr 웹 타입 검사·린트·단위 331개 파일 2,987건·빌드가 통과했다. `108d19991`에서 mvr로 가상 프로젝트 분류, 검출, 영역 분할, 이상 영역 화면을 두 크기로 다시 확인했다. 자동 합격 카드와 근거 보기 단추가 겹치지 않았다. 검출에서 19장 중 3장의 위치를 놓친 것과 합격으로 나간 불량 0장이 따로 보였다.

## 공동 작업본을 다시 합친 자리

`108d19991`에 공동 작업본 `b60685c470`을 합친 커밋은 `05458f4889`다. 충돌 9개 파일 19곳을 대조했다. 이전 머리에서의 mvr 가상 브라우저 106개 파일은 945건 통과, 53건 생략했고 다음 팀 브라우저는 시작하지 않았다.

- 평가 작업에서 사라진 줄 22개는 판독 함수 교체, 목록의 파일 대조, 두 기준 장수 결합, 검사 거절 순서와 가져오기 변경이다.
- 공동 작업본에서 사라진 15줄은 방향 확인 범위를 학습까지 넓힌 곳, 읽지 못한 경우의 세 번째 답, 검증과 시험 양쪽의 거절, 사진 배정과 비율의 단일 계산, 검출기의 평가 판독 함수다. 양쪽 모두 이름 중복이 없고, 사라진 15개와 14개 문구의 남은 참조도 없다.
- 공동 작업본에 비해 엄격한 예상 실패는 회전 박스 파일 명단에서 하나를 해제했다. 방향·시험·합격선의 추가 생략 조건 세 개는 필요한 별도 환경이 없을 때만 쓴다.
- 방향 확인과 검출기의 두 평가 파일을 `stored_results`로 읽는다. 현재 모델의 결과가 손상되면 새 평가를 막는다. 그 전 평가의 복사본에 문제가 있을 때도 놓친 불량의 기록은 지우지 않는다.
- 다른 파일로 잰 수치는 검사 거절 이유로 쓰지 않는다. 사용 판단은 평가 미측정, 오늘은 결과 확인을 권한다. 모델의 두 집단에서 각각 놓친 불량을 확인하고 검사 부적합은 검사 영역이 나중에 바뀌어도 지정 사유를 받는다.
- 목록에서는 파일 판독을 기다리지 않는다. 검출기가 다른 기준의 평가를 확인할 때도 목록에서 이미 읽어 둔 파일 정보만 사용한다. 누락된 평가를 만드는 일과 모델 폴더 밖의 기록은 공동 작업본의 공용 작업을 따른다.
- 5장 이상으로 판단하는 조건과 자동 합격의 장수 조건을 구분했다. 이 둘과 첫 학습 전 예상에 같은 배정을 사용한다. 사유 입력란 시험과 운영 준비로 초점을 옮기는 시험을 모두 유지했다.
- mvr에서 교체한 파일·보관 위치·손상 세 경우를 시험 사진으로도 확인했다. 첫 실행은 `test_weak_model_no_pass_2026_12_25.py`, `test_crosscheck_explain_merge_2026_12_28.py`, 업그레이드 변화·복원 손실·대조·백업 명단 6개 파일 198건 통과, 2건 예상 실패, 1건 실패였다. 새로 작성한 폴더 밖 보관 시험이 예전 지정 기록을 만드는 과정에서 지금 지정 절차를 호출해 평가 파일까지 만들었다. 이 경우는 양쪽 부모에 없으며 mvr에서 정리 플러그인을 빼고 1건 실패했다. 이전과 같이 지정 시점의 파일 목록만 기록한 뒤 같은 파일 전체가 플러그인 없이 14건 통과했다.
- `466d49e52`에서 mvr의 세 생성기 대조와 린트는 통과했다. 단위 시험은 333개 파일 3,007건 통과했으나 모델 목록에서 같은 거절을 두 번 확인해 별도 타입 오류 1건으로 단위 시험 단계와 타입 검사·빌드가 실패했다. 두 부모에는 같은 확인이 한 번씩만 있다. mvr에서 새 공동 작업본도 타입 검사가 통과했다. 평가를 읽을 수 없는 이유를 미측정 문구보다 먼저 한 번만 알리게 했다.

### 실서버 브라우저에서 더 확인한 내용

- 공동 작업본을 다시 합치기 전에 시작한 mvg http 52257891574의 최종 결과는 112개 파일에서 760건 통과, 19건 실패, 5건 오류, 10건 생략이다. 같은 실행을 중복해서 세지 않았다. 서비스가 응답하지 않은 경우도 오류에 들어 있다.
- 화질 개선, 놓친 불량 수, 재검 예상량, 첫 검출 학습, 운영 추이의 다섯 경우를 mvr에서 이전 공동 작업본과 방향 가지에 대조해 각각 5건 통과했다. 분할 가지에서는 2건 통과, 3건 실패했다. 일반 검출의 시험 성적이 이미 8장으로 나왔고, 첫 학습 비율 설정을 여는 문장이 바뀌었으며, 시험인지 확인할 수 없는 모형 자료를 자동 합격 근거로 쓰지 않았다.
- 새 검출 학습은 시험 성적을 확인한다. 예전 검출 학습이 검증 성적만 보관했던 경우를 따로 만들어, 시험 사진의 첫 사용을 확인하기 전에 비교나 화질 개선 요청이 나가지 않는지도 계속 대조한다.
- 미측정과 0장을 구분한다. 같은 불량 8장도 시험으로 잰 경우만 자동 합격 조건 표에 넣는다. 검증에서 놓친 불량은 시험 사진에서 놓친 수와 더하지 않고 사유를 받는다.
- 학습에서 비율을 바꾸는 길은 첫 학습 때만 열린다. 빈칸을 0으로 채워 보내지 않으며, 0을 직접 입력할 수 있는 경우를 30장 미만으로 한정해 안내한다.
- 영역 분할은 이전 공동 작업본에서 mvr 1건 통과했다. 방향 가지에서는 비율 설정을 지나 ‘영역 1 확인’ 단추에서 1건 실패했다. 그 가지의 실제 단추는 ‘영역 1 불량 확인’이다. 분할 가지에서는 바뀐 학습 안내에서 1건 실패했다. 두 가지를 합친 뒤에는 ‘학습 방식’의 비율 설정을 거치고 현재 단추로 확인한다.
- mvr에서 회전 박스, 영역 분할, 박스 검출, 이상 영역 찾기, 작업창 크기, 첫 학습의 평가 안내, 놓친 불량, 학습 비율, 재검 양, 운영 추이와 재시도 등을 함께 실행해 35건 통과, 2건 실패했다. 첫 학습에 양품을 묻는 단추 두 개의 순서가 달라졌고 검증 성적만 남긴 예전 검출 기록의 오류 때문에 시험을 사용하기 전 안내가 나오지 않았다.
- mvg browser 52299057607에서 가상 서버 109개 파일은 961건 통과, 53건 생략, 실패·오류 0건이다. 지정 사유 입력란, 결과에서 운영으로 가는 단추와 방향 확인을 포함한다.

### 공동 작업본과 다시 대조한 백엔드 시험

- mvg pytest 52284322094에서 891개 파일은 20,640건 통과, 9건 실패, 163건 예상 실패, 152건 생략이었다. mvg pytest 52298536827에서 실패한 여섯 파일을 한 프로세스로 실행해 128건 통과, 8건 실패, 1건 생략했다. 이전 버전의 파일 기록 시점 시험은 두 번째에 통과했다.
- mvr에서 실패한 함수의 매개변수를 모두 펼쳐 정리 플러그인 없이 실행해 8건 통과, 7건 실패했다. 파일 기록 시점과 서비스 쓰기 제한은 통과했다.
- 같은 함수를 가진 부모에 대조했다. mvr에서 이전 공동 작업본 10건, 방향 가지 9건, 분할 가지 10건, 새 공동 작업본 10건, 다시 합치기 전 평가 병합본 15건이 통과했다. 각 경우가 있었던 곳은 다음과 같다. 서비스 쓰기 제한과 영역 분할 첫 화면은 다섯 곳 모두에 있다. 파일 기록 시점은 두 공동 작업본과 평가 병합본에 있다. 읽지 못한 평가의 두 화면은 평가 병합본에만 있다. 확인 작업이 실패한 경우는 방향 가지와 평가 병합본, 검출 측정 대조는 분할 가지와 평가 병합본에 있다.
- 업그레이드가 파일 기록을 마친 뒤에도 사진 확인은 진행 중일 수 있어 이 시험은 작업을 기다리고 근거가 유효함을 확인한다. 평가 파일은 실제 서버가 읽는 바이트에서 읽기 오류를 재현했다. 잘못된 영역 기록을 본 첫 화면의 답은 미확인으로, 검사 합격 근거는 미측정으로 확인했다.
- 손상된 검증 파일은 평가의 오류로 알리고, 판독 중 실패는 방향 확인 결과를 모름으로 기록한다. 검출기의 숫자가 서로 어긋난 기록은 다시 써 버리지 않는다. 숫자가 서로 맞아도 지정 때 기록과 다른 측정은 쓰지 않는다. 두 경우를 별도로 검사했다.
- 첫 학습에서 세 폴더를 함께 넣는 시험은 mvr로 이전·새 공동 작업본 각 1건 통과했다. 두 평가 가지에는 없다. 한 번에 추가된 폴더는 기존처럼 이름순으로 단축키를 주고 먼저 있던 이름표의 자리는 유지했다. 사진을 나눈 순서와 별개다.
- 여섯 파일과 이름표 순서 파일을 mvr에서 통째로 재실행해 152건 통과, 생략·실패 0건이었다. 실제 서버에서 이름표 순서 1건은 통과했다. 이전 검출 기록 1건은 검증의 놓친 박스를 다시 측정해도 처음 조회한 시험 성적이 보관되어 실패했다. 예전 형식을 만드는 시험에서 첫 조회 전과 같이 검증 파일만 남겼다.
- 첫 조회 전에 보관된 시험 성적이 없도록 만든 뒤 mvr에서 화질 개선의 확인 절차 1건이 통과했다. 현재 방식으로 학습한 두 모델에서 시험 8장씩을 확인하고, 예전 방식으로 검증 사진만 다시 측정한 두 모델에서 취소 전후로 시험을 쓴 기록이 없음을 확인했다.

### 마지막 화면 확인

- `4d734a879`에서 mvr의 API 두 종류와 도우미 범위 대조, 웹 타입 검사·린트·단위 시험 333개 파일 3,007건·빌드가 통과했다. 생략과 실패는 0건이다.
- mvr에서 실제 서버 임시 브라우저 사례 4건이 통과했다. 1366×768과 1920×1080에서 불량 20장과 양품 20장의 첫 사진 화면에 시험 불량 3장, 양품 3장, 사용 판단 5장, 자동 합격 근거 30장이 한 줄에 보였다. 학습 시작에는 현재 비율에서 불량 사진 200장이 필요하다는 안내와 비율 설정 링크가 있다. 작은 화면에도 학습 시작 단추가 보였다.
- 같은 두 크기로 가상 서버에서 운영 모델을 처음 지정할 때와 교체할 때를 확인했다. 다른 운영 모델과 후보의 사진 방향을 모두 확인하는 동안 두 모델의 놓친 수가 ‘미측정’이었다. 학습 사진 12장의 방향이 달랐던 경우에는 시험·검증의 놓침을 나누어 표시하고 다시 학습해야 하는 이유도 보였다. 설명을 펼치고 위쪽 표를 움직여도 ‘지정 사유 (필수)’의 제목과 입력란 전체가 단추 위에 남았다.
- 분할 설정에서 세 번째 칸을 비우고 ‘시작 전 점검’을 눌렀다. 1920×1080에서는 30장 미만일 때만 시험을 0으로 둘 수 있다는 안내가 비율 아래에 보였다. 1366×768에서 점검 단추로 이동하면 빨간 ‘표시된 칸을 고친 뒤 시작하십시오’가 보였고 비율 입력란은 위로 벗어났다. 비율을 입력하면 60·20·20%로 점검을 보냈다.

<details>
<summary>실패한 시험 이름과 실행한 파일 목록</summary>

## 도중에 실패한 시험 이름

같은 실패를 다시 확인한 경우에는 처음 확인한 곳에만 적었다. 자료 수집과 실행 준비 단계에서 멈춘 경우는 위에 따로 기록했다.

### mvr 방향 확인 첫 실행

```text
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_classifier_trained_on_tagged_photos_answers_the_same_at_evaluation_and_at_inspection
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_folder_or_a_watched_folder_hands_every_family_the_upright_picture[False]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_folder_or_a_watched_folder_hands_every_family_the_upright_picture[True]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_line_request_hands_every_family_the_upright_picture
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass[both]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass[evaluation]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass[fine-tuned]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass[no tagged photo]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_model_trained_on_turned_photos_needs_a_new_training_for_automatic_pass[training]
backend/tests/test_model_input_orientation_2026_12_22.py::test_a_new_training_records_its_rule_and_needs_no_look_at_its_photos
backend/tests/test_model_input_orientation_2026_12_22.py::test_an_unreadable_training_photo_counts_as_turned
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-one-photo prediction-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-one-photo prediction-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-one-photo prediction-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-one-photo prediction-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-stored evaluation-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-stored evaluation-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-stored evaluation-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[anomaly-stored evaluation-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-staged training input-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-staged training input-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-staged training input-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-staged training input-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-stored evaluation-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-stored evaluation-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-stored evaluation-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[patch segmentation-stored evaluation-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-staged training input-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-staged training input-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-staged training input-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-staged training input-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-stored evaluation-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-stored evaluation-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-stored evaluation-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[segmentation-stored evaluation-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-staged training input-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-staged training input-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-staged training input-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-staged training input-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-stored evaluation-3]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-stored evaluation-5]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-stored evaluation-6]
backend/tests/test_model_input_orientation_2026_12_22.py::test_every_family_is_given_the_upright_picture[text reading-stored evaluation-8]
backend/tests/test_model_input_orientation_2026_12_22.py::test_the_fine_tuning_rows_carry_the_policy_version_and_the_rule
backend/tests/test_model_input_orientation_2026_12_22.py::test_the_held_out_evaluation_of_a_search_accepts_the_staged_copies_and_still_notices_a_change[False]
backend/tests/test_model_input_orientation_2026_12_22.py::test_the_held_out_evaluation_of_a_search_accepts_the_staged_copies_and_still_notices_a_change[True]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_a_start_and_an_opening_answer_while_the_photos_are_still_read
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_figures_that_stand_and_the_reason_of_the_hold
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_no_figure_of_an_evaluation_that_does_not_stand[False]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_assistant_gets_no_figure_of_an_evaluation_that_does_not_stand[True]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_designation_preview_names_the_training_beside_figures_that_stand
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_forecast_names_the_training_and_asks_for_no_more_defects
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_model_list_has_only_figures_that_stand[evaluation0]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_model_list_has_only_figures_that_stand[evaluation1]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_preview_names_the_training_of_the_current_model_too
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_report_gives_the_training_as_the_reason[evaluation0]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_report_gives_the_training_as_the_reason[evaluation1]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_the_report_of_a_model_that_is_not_checked_says_that
```

### mvr 방향 확인과 승인

```text
backend/tests/test_v2_oriented.py::test_a_rotated_model_is_designated_only_with_its_recorded_and_approved_weights[False]
backend/tests/test_v2_oriented.py::test_a_rotated_model_is_designated_only_with_its_recorded_and_approved_weights[True]
backend/tests/test_v2_oriented.py::test_oriented_worker_journey[rfdetr_nano_obb-384]
```

### mvr 회전 박스와 현장 근거

```text
backend/tests/test_field_evidence.py::test_a_rotated_detector_is_held_for_its_kind_and_a_scratch_model_for_its_missing_file
```

### mvr 분할과 기준

```text
backend/tests/test_certifying_cohort_2026_12_22.py::test_a_detector_is_held_until_the_same_photos_are_measured_at_the_criterion_in_use
backend/tests/test_certifying_cohort_2026_12_22.py::test_a_miss_in_either_cohort_keeps_the_pass_closed[anomaly-anomaly_rows]
backend/tests/test_certifying_cohort_2026_12_22.py::test_a_miss_in_either_cohort_keeps_the_pass_closed[segmentation-mask_rows]
backend/tests/test_certifying_cohort_2026_12_22.py::test_a_one_button_detection_training_stores_what_it_measured_on_its_test_photos
backend/tests/test_certifying_cohort_2026_12_22.py::test_a_segmentation_defect_that_goes_to_a_person_is_no_miss
backend/tests/test_certifying_cohort_2026_12_22.py::test_detection_and_classification_follow_the_same_rule[test-stored_evaluation]
backend/tests/test_certifying_cohort_2026_12_22.py::test_detection_and_classification_follow_the_same_rule[val-held]
backend/tests/test_certifying_cohort_2026_12_22.py::test_the_counts_are_taken_again_at_the_criterion_in_use[anomaly-anomaly_rows-0.9]
backend/tests/test_certifying_cohort_2026_12_22.py::test_the_counts_are_taken_again_at_the_criterion_in_use[segmentation-mask_rows-0.7]
backend/tests/test_certifying_cohort_2026_12_22.py::test_the_report_cover_reads_the_same_answer
backend/tests/test_certifying_cohort_2026_12_22.py::test_the_test_photos_certify_and_the_reason_names_them_and_their_number[anomaly-anomaly_rows]
backend/tests/test_certifying_cohort_2026_12_22.py::test_the_test_photos_certify_and_the_reason_names_them_and_their_number[segmentation-mask_rows]
backend/tests/test_certifying_cohort_2026_12_22.py::test_validation_photos_never_certify_however_many_there_are[anomaly-anomaly_rows]
backend/tests/test_certifying_cohort_2026_12_22.py::test_validation_photos_never_certify_however_many_there_are[segmentation-mask_rows]
backend/tests/test_operating_model.py::test_designation_requires_current_evaluation[segmentation]
backend/tests/test_pass_line_2026_12_23.py::test_the_advice_for_a_missing_pass_line_names_its_cause_and_never_more_defect_photos
backend/tests/test_pass_line_2026_12_23.py::test_the_screens_before_a_training_say_when_the_default_cannot_get_a_pass_line
```

### mvr 공개 실행 제외

```text
backend/tests/test_crosscheck_integration_repairs_2026_12_27.py::test_refused_new_measurement_does_not_replace_stored_detector_evidence
backend/tests/test_crosscheck_integration_repairs_2026_12_27.py::test_unreadable_detector_photo_names_the_input
```

### mvr 단건 합격 확인

```text
backend/tests/test_one_checked_reading_2026_12_25.py::test_a_changed_file_holds_the_pass_at_the_single_photo
backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[anomaly]
backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[detection]
backend/tests/test_single_photo_door_2026_12_25.py::test_the_other_kinds_pass_without_a_hold[segmentation]
```

### mvr 시작 시 합격 정책

```text
backend/tests/test_missed_evidence.py::test_a_start_goes_on_when_the_results_of_one_project_cannot_be_read
```

### mvg 52242938599에서 추가로 나온 경우

```text
backend/tests/test_same_photos_same_split_2026_12_27.py::test_the_same_photos_are_divided_the_same_way[anomaly]
backend/tests/test_same_photos_same_split_2026_12_27.py::test_the_same_photos_are_divided_the_same_way[chosen-ratios]
backend/tests/test_same_photos_same_split_2026_12_27.py::test_the_same_photos_are_divided_the_same_way[classification]
backend/tests/test_same_photos_same_split_2026_12_27.py::test_the_same_photos_are_divided_the_same_way[detection]
backend/tests/test_same_photos_same_split_2026_12_27.py::test_the_same_photos_are_divided_the_same_way[segmentation]
backend/tests/test_same_photos_same_split_2026_12_27.py::test_two_uploads_in_another_order_are_divided_the_same_way
backend/tests/test_split_record_2026_12_22.py::test_a_label_taken_off_and_set_again_keeps_the_recorded_split[anomaly]
backend/tests/test_split_record_2026_12_22.py::test_an_import_puts_copies_with_their_picture[anomaly]
backend/tests/test_split_record_2026_12_22.py::test_the_part_key_guard_is_the_same_in_both_request_shapes[anomaly]
```

### mvr 지정 사유의 검증 기록

```text
backend/tests/test_designation_reasons_2026_12_25.py::test_every_count_of_a_miss_in_the_preview_is_asked_about[candidate.selectionMissed]
backend/tests/test_designation_reasons_2026_12_25.py::test_every_count_of_a_miss_in_the_preview_is_asked_about[candidateTest.selectionMissed]
backend/tests/test_designation_reasons_2026_12_25.py::test_every_count_of_a_miss_in_the_preview_is_asked_about[candidateTraining.evaluation.selectionMissed]
backend/tests/test_designation_reasons_2026_12_25.py::test_every_count_of_a_miss_in_the_preview_is_asked_about[passCriterion.facts.selectionMissed]
```

### mvg pytest 52248647518에서 추가로 나온 경우

```text
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_a_lost_evaluation_is_said_at_once[0.7]
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_a_lost_evaluation_is_said_at_once[None]
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_the_figures_of_a_stopped_model_are_called_earlier_ones_only_when_they_are[False]
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_the_figures_of_a_stopped_model_are_called_earlier_ones_only_when_they_are[True]
backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[label-full]
backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else
backend/tests/test_crosscheck_drift_2026_12_20.py::test_same_detection_scores_look_shifted
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_empty_draft_preserves_evaluation_truth[detection]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_empty_draft_preserves_evaluation_truth[segmentation]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_legacy_defect_to_good_is_not_a_cosmetic_rename
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[bulk-clear]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[bulk-delete]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[clear]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[delete]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_miss_stays_in_the_denominator[exclude]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_missed_region_remains_until_agreement[evaluation-detection]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_missed_region_remains_until_agreement[evaluation-segmentation]
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_original_survives_request_split_change_restore_and_export
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_rename_after_agreement_preserves_both_people
backend/tests/test_crosscheck_labelask_2026_12_22.py::test_restored_and_confirmed_is_accounted_for
backend/tests/test_day_one_routing.py::test_detection_report_and_inspection_agree_photo_by_photo
backend/tests/test_edge_labels_2026_12_27.py::test_photo_labels_do_not_change_other_model_kinds[anomaly]
backend/tests/test_edge_labels_2026_12_27.py::test_photo_labels_do_not_change_other_model_kinds[detection]
backend/tests/test_evaluation_sheet_basis.py::test_one_reading_gives_the_two_hashes_the_other_sides_store[turned-jpeg]
backend/tests/test_evaluation_sheet_basis.py::test_one_reading_gives_the_two_hashes_the_other_sides_store[turned-png]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_a_model_that_was_trained_without_the_region_of_its_search_is_known[detection]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_a_model_that_was_trained_without_the_region_of_its_search_is_known[segmentation]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[detection-automatic]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[detection-chosen by a person]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[segmentation-automatic]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_every_candidate_is_trained_with_the_painted_photos[segmentation-chosen by a person]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[detection-automatic-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[detection-automatic-True]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[detection-chosen by a person-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[detection-chosen by a person-True]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[segmentation-automatic-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[segmentation-automatic-True]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[segmentation-chosen by a person-False]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_candidates_differ_in_their_options_only[segmentation-chosen by a person-True]
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py::test_the_result_page_is_told_and_the_designation_is_not_refused[detection]
backend/tests/test_evidence_outlook.py::test_every_reason_of_the_gate_has_a_sentence
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_a_search_without_field_photos_has_no_mark[detection]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_a_search_without_field_photos_has_no_mark[segmentation]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[detection-automatic]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[detection-chosen by a person]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[segmentation-automatic]
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py::test_every_candidate_carries_the_mark_of_the_first[segmentation-chosen by a person]
backend/tests/test_good_label_readers_2026_12_24.py::test_every_reader_of_the_good_label_has_an_answer_for_a_missed_defect
backend/tests/test_good_label_waiting_2026_12_24.py::test_the_miss_stays_a_defect_until_two_people_settle_it
backend/tests/test_inspection_runs.py::test_classification_mode_matches_the_inspection_with_renamed_and_recorded_normal_labels
backend/tests/test_label_names_2026_12_25.py::test_a_label_takes_back_its_own_earlier_name
backend/tests/test_label_names_2026_12_25.py::test_a_project_of_an_earlier_version_has_no_free_known_name
backend/tests/test_label_names_2026_12_25.py::test_no_label_takes_the_known_name_of_another
backend/tests/test_label_names_2026_12_25.py::test_the_role_that_comes_back_finds_every_earlier_name
backend/tests/test_label_requests.py::test_a_previous_evaluation_that_cannot_be_read_stops_no_new_one
backend/tests/test_missed_evidence.py::test_a_good_label_changed_before_the_record_existed_can_be_confirmed_by_two
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[DELETE FROM missed_truths]
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='[]']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='{"label": 7}']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body='{']
backend/tests/test_missed_evidence.py::test_a_miss_whose_marks_cannot_be_read_stays_a_miss_and_is_not_learned[UPDATE missed_truths SET body=CAST(x'7B22FF227D' AS TEXT)]
backend/tests/test_missed_evidence.py::test_a_recorded_miss_without_its_picture_counts_as_a_miss
backend/tests/test_missed_evidence.py::test_a_result_row_that_cannot_be_read_stops_no_save_and_hides_no_other_miss
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[body]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[kind]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[model]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[photo]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[pixels]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[sha256]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[source]
backend/tests/test_missed_evidence.py::test_a_text_that_is_not_utf_8_stops_no_reading_and_ends_no_miss[truth]
backend/tests/test_missed_evidence.py::test_marks_that_cannot_be_read_hold_a_detection_photo_out_of_the_training
backend/tests/test_model_files_unreadable_2026_12_27.py::test_a_measurement_that_could_not_be_made_takes_no_model_away[anomaly]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_a_measurement_that_could_not_be_made_takes_no_model_away[detection]
backend/tests/test_model_files_unreadable_2026_12_27.py::test_a_measurement_that_could_not_be_made_takes_no_model_away[segmentation]
backend/tests/test_model_use.py::test_segmentation_compares_validation_photos_at_current_threshold
backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[detection]
backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[detection]
backend/tests/test_one_checked_reading_2026_12_25.py::test_a_deep_file_is_a_damaged_one[segmentation]
backend/tests/test_one_checked_reading_2026_12_25.py::test_a_later_evaluation_is_refused_and_nothing_is_lost[own-classification]
backend/tests/test_one_checked_reading_2026_12_25.py::test_a_line_request_asks_once_and_the_next_one_does_not_ask[classification]
backend/tests/test_one_checked_reading_2026_12_25.py::test_the_card_of_the_report_says_what_its_table_says[classification]
backend/tests/test_one_checked_reading_2026_12_25.py::test_the_start_page_with_scores_of_another_form[scores0]
backend/tests/test_one_checked_reading_2026_12_25.py::test_the_start_page_with_scores_of_another_form[scores1]
backend/tests/test_one_checked_reading_2026_12_25.py::test_the_start_page_with_scores_of_another_form[scores4]
backend/tests/test_one_record_stops_no_map_2026_12_23.py::test_a_step_of_the_start_that_raises_for_one_project_stops_no_start[evaluation photos]
backend/tests/test_one_verdict_at_every_exit.py::test_a_stored_evaluation_without_the_record_of_upright_reading_lets_nothing_pass
backend/tests/test_one_verdict_at_every_exit.py::test_the_servers_own_round_finds_the_evaluation_and_the_training_photos_by_the_folder
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_in_the_middle_of_a_running_line[folder]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_in_the_middle_of_a_running_line[line]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_that_the_group_watch_can_see[folder]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_that_the_group_watch_can_see[line]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_under_the_same_light_in_the_middle_of_a_running_line[folder]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_under_the_same_light_in_the_middle_of_a_running_line[line]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_under_the_same_light_is_never_held[folder]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_a_changed_part_under_the_same_light_is_never_held[line]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_five_photos_of_another_part_hold_the_known_photo_after_them[folder]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_five_photos_of_another_part_hold_the_known_photo_after_them[line]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_the_first_photo_of_another_part_goes_to_a_person[folder-bar]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_the_first_photo_of_another_part_goes_to_a_person[folder-plate]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_the_first_photo_of_another_part_goes_to_a_person[line-bar]
backend/tests/test_photo_hold_gap_2026_12_22.py::test_the_first_photo_of_another_part_goes_to_a_person[line-plate]
backend/tests/test_same_name_2026_12_25.py::test_a_deleted_good_label_that_comes_back_in_another_spelling_keeps_its_names[Fine-fine]
backend/tests/test_same_name_2026_12_25.py::test_a_deleted_good_label_that_comes_back_in_another_spelling_keeps_its_names[\uc815\uc0c1-\u110c\u1165\u11bc\u1109\u1161\u11bc]
backend/tests/test_same_name_2026_12_25.py::test_a_deleted_good_label_that_comes_back_in_another_spelling_keeps_its_names[fine-FINE]
backend/tests/test_single_photo_door_2026_12_25.py::test_a_patch_model_passes_nothing_at_any_door[classification-False]
backend/tests/test_single_photo_door_2026_12_25.py::test_a_patch_model_passes_nothing_at_any_door[classification-True]
backend/tests/test_single_photo_door_2026_12_25.py::test_even_a_network_answer_is_not_a_pass_without_a_model_identity[anomaly]
backend/tests/test_single_photo_door_2026_12_25.py::test_even_a_network_answer_is_not_a_pass_without_a_model_identity[segmentation]
backend/tests/test_stored_misses_2026_12_24.py::test_every_place_that_hands_out_the_stored_numbers_keeps_the_misses
backend/tests/test_team_contents_names_2026_12_23.py::test_every_name_the_product_writes_is_in_the_backup_list_or_left_out_with_a_reason
backend/tests/test_v2_training_options.py::test_an_all_good_candidate_misses_the_recorded_defect[classification_rows]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_that_is_good_at_the_raised_threshold_still_passes[detection]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_that_is_good_at_the_raised_threshold_still_passes[segmentation]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[detection]
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_a_model_too_weak_for_the_raised_threshold_passes_nothing_by_itself[segmentation]
```

### mvr 새 공동 작업본을 합친 뒤

```text
backend/tests/test_weak_model_no_pass_2026_12_25.py::test_beside_evaluation_keeps_test_and_validation
```

### mvg pytest 52284322094

```text
backend/tests/test_detector_measurement_2026_12_23.py::test_a_designation_takes_over_what_was_measured_before_it
backend/tests/test_detector_measurement_2026_12_23.py::test_a_measurement_of_the_operating_model_counts_only_as_the_project_recorded_it
backend/tests/test_evaluation_files_2026_12_25.py::test_a_model_from_before_this_version_says_when_its_files_were_noted[release locks closed]
backend/tests/test_home_retrain.py::test_segmentation_follows_the_result_screen[saved5-False]
backend/tests/test_home_retrain.py::test_segmentation_follows_the_result_screen[saved6-False]
backend/tests/test_may_inspect_2026_12_25.py::test_unreadable_evaluation_advises_review_and_holds_passes[detection]
backend/tests/test_may_inspect_2026_12_25.py::test_unreadable_evaluation_advises_review_and_holds_passes[segmentation]
backend/tests/test_orientation_check_in_background_2026_12_23.py::test_a_check_that_fails_says_so_and_not_that_it_still_runs
```

### mvr 팀 서버에서 실패한 시험 이름


```text
박스 고치기 요청: 다른 사람이 편집기에서 고쳐 확정하고, 혼자서는 놓친 불량의 박스를 모두 지울 수 없다
표시를 지우는 요청 1920×1080 박스: 지울 표시로 확대해 열고, 사유 없이는 지울 수 없다
사내 계정으로 다른 사람이 로그인해도 열려 있던 다른 탭이 곧바로 오늘을 연다
로그인 확인에 실패하면 사용자 추가와 변경을 보내지 않고 입력을 보존한다
사용자를 추가하면서 프로젝트 역할을 정하고, 그 검사자는 새 검사 묶음 없이 시작한다
오늘을 열어 둔 동안 다른 사람이 추가한 프로젝트와 바꾼 역할을 반영한다
이전 명단에서 보낸 기본 역할과 개별 역할 변경을 거절하고 최신 권한을 다시 읽는다
소유권 이전 대화상자를 연 뒤 권한이 바뀌면 이전을 중단하고 새 명단에서 다시 확인한다
개별 역할이 있는 프로젝트 소유자의 권한을 표시하고 관리자 확인 후에만 담당자로 되돌린다
지정한 사람만 보던 프로젝트를 팀에 열기 전에 새로 접근할 역할을 낮춘다
```

### mvr 실제 서버에서 실패한 시험 이름


```text
e2e-http/pass-progress.spec.ts:55:1 › 남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다
e2e-http/pass-progress.spec.ts:97:1 › 불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다
e2e-http/pass-progress.spec.ts:109:1 › 평가에서 놓친 불량이 있으면 이 모델로 충족할 수 없다고 알리고 예상값을 보이지 않는다
e2e-http/result-fixes.spec.ts:111:3 › 지정 창의 줄 이름과 수가 한 자씩 접히지 않는다 (1366)
e2e-http/result-fixes.spec.ts:111:3 › 지정 창의 줄 이름과 수가 한 자씩 접히지 않는다 (1920)
e2e-http/result-line.spec.ts:14:3 › 검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (1366)
e2e-http/result-line.spec.ts:14:3 › 검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (1920)
e2e-http/training-facts.spec.ts:324:1 › 이름표가 셋인 모델의 결과 화면은 보류의 까닭으로 이름표 수를 말한다
e2e-http/training-sample.spec.ts:5:1 › 사진 다섯 장에 연달아 이름표를 붙이는 동안 평가 안내와 사진 자리가 유지된다
e2e-http/training.spec.ts:56:1 › 고급 학습: 설정으로 학습하고, 이어 학습의 거절 이유를 보며, 모델을 비교·지정하고, 후보 시험을 복구·중지한다
e2e-http/calibration.spec.ts:281:1 › 재검 예상량을 기다리는 중과 연결 실패를 구별하며 같은 화면에서 다시 시도한다
e2e-http/mg-sample.spec.ts:5:1 › 사진 다섯 장에 연달아 이름표를 붙이는 동안 평가 안내와 사진 자리가 유지된다
e2e-http/training.spec.ts:51:1 › 고급 학습: 설정으로 학습하고, 이어 학습의 거절 이유를 보며, 모델을 비교·지정하고, 후보 시험을 복구·중지한다
e2e-http/oriented.spec.ts:19:1 › 회전 박스: 그리고 돌리고 머리 방향을 정하고, 내보내고, 학습해 축 정렬 크롭까지
e2e-http/oriented.spec.ts:18:1 › 회전 박스: 그리고 돌리고 머리 방향을 정하고, 내보내고, 학습해 축 정렬 크롭까지
e2e-http/enhancement.spec.ts:41:1 › 일반 검출 학습에서 따로 둔 시험 사진도 모델 비교와 보정 확인 전에 사용 여부를 묻는다
e2e-http/training-navigation.spec.ts:4:1 › 첫 검출 학습 전에 시험 사진을 따로 둘 수 있고 비워 둔 칸을 0으로 보내지 않는다
e2e-http/trends.spec.ts:110:1 › 운영 추이: 화면의 숫자가 서버의 결정 기록 집계와 같고, 결정 기록을 사진 이름으로 찾는다
e2e-http/apply.spec.ts:103:1 › 영역 분할: LabelMe를 올려 마스크를 고치고, 다른 곳에서 바뀌면 충돌을 알리며, 학습·결과·새 사진 판정·폴더 검사까지 걷는다
e2e-http/apply.spec.ts:103:1 › 영역 분할: LabelMe를 올려 마스크를 고치고, 다른 곳에서 바뀌면 충돌을 알리며, 학습·결과·새 사진 판정·폴더 검사까지 걷는다 (1.4h)
e2e-http/enhancement.spec.ts:43:1 › 일반 검출 학습에서 따로 둔 시험 사진도 모델 비교와 보정 확인 전에 사용 여부를 묻는다
e2e-http/first-day.spec.ts:381:1 › 학습 전에 어느 이름표가 양품인지 한 번 묻고, 답한 이름표나 종류만 분류로 진행한다
```

### mvg http 52257891574에서 실패하거나 오류로 끝난 시험 이름


```text
FAILURE region.spec.ts :: 검사 영역: 그려 저장하면 서버가 판을 올리고 운영 모델의 자동 합격을 보류하며, 다시 평가한 결과를 확인한다
FAILURE result-fixes.spec.ts :: 지정 창의 줄 이름과 수가 한 자씩 접히지 않는다 (1366)
FAILURE result-fixes.spec.ts :: 지정 창의 줄 이름과 수가 한 자씩 접히지 않는다 (1920)
FAILURE result-line.spec.ts :: 검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (1366)
FAILURE result-line.spec.ts :: 검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (1920)
FAILURE routing.spec.ts :: 분류: 결과 확인의 자동 합격 카드가 서버가 계산한 하루 재검 양과 남은 근거를 보인다
ERROR pass-progress.spec.ts :: 남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다
ERROR pass-progress.spec.ts :: 불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다
FAILURE pass-progress.spec.ts :: 평가에서 놓친 불량이 있으면 이 모델로 충족할 수 없다고 알리고 예상값을 보이지 않는다
ERROR apply.spec.ts :: 영역 분할: LabelMe를 올려 마스크를 고치고, 다른 곳에서 바뀌면 충돌을 알리며, 학습·결과·새 사진 판정·폴더 검사까지 걷는다
FAILURE calibration.spec.ts :: 재검 예상량을 기다리는 중과 연결 실패를 구별하며 같은 화면에서 다시 시도한다
FAILURE training-facts.spec.ts :: 이름표가 셋인 모델의 결과 화면은 보류의 까닭으로 이름표 수를 말한다
FAILURE training-facts.spec.ts :: 처음부터 학습한 모델의 결과 화면은 보류의 까닭으로 없는 파일을 말한다
FAILURE training-navigation.spec.ts :: 첫 검출 학습 전에 시험 사진을 따로 둘 수 있고 비워 둔 칸을 0으로 보내지 않는다
FAILURE training-sample.spec.ts :: 사진 다섯 장에 연달아 이름표를 붙이는 동안 평가 안내와 사진 자리가 유지된다
FAILURE training.spec.ts :: 고급 학습: 설정으로 학습하고, 이어 학습의 거절 이유를 보며, 모델을 비교·지정하고, 후보 시험을 복구·중지한다
FAILURE trends.spec.ts :: 운영 추이: 화면의 숫자가 서버의 결정 기록 집계와 같고, 결정 기록을 사진 이름으로 찾는다
FAILURE enhancement.spec.ts :: 일반 검출 학습에서 따로 둔 시험 사진도 모델 비교와 보정 확인 전에 사용 여부를 묻는다
FAILURE first-day.spec.ts :: 학습 전에 어느 이름표가 양품인지 한 번 묻고, 답한 이름표나 종류만 분류로 진행한다
FAILURE journey.spec.ts :: 불량 위치 검출: 실제 사진의 박스와 충돌을 확인하고 학습·검증·판정한다
FAILURE missed-counts.spec.ts :: 놓친 불량과 위치를 찾지 못한 불량 사진: 모든 화면이 같은 두 수를 다른 이름으로 보인다
ERROR operation-after-changes.spec.ts :: 삭제·두 사람 확인·모델 지정 뒤에도 운영 현황과 운영 추이가 무엇을 센 수인지 말한다
ERROR operation-samples.spec.ts :: 운영 현황에서 이미 뽑힌 표본의 묶음 수와 고정 기한을 확인하고 미확인 상태를 구분한다
FAILURE operations-retry.spec.ts :: 운영 알림과 관리 정보 조회가 끊기면 내용을 구별해 알리고 화면에서 다시 읽는다
```

## 실행한 시험 파일

### mvg 백엔드 · `backend/tests` 891개

```text
test_a_good_role_without_its_label_ends_2026_12_26.py
test_a_lost_evaluation_starts_one_job_2026_12_25.py
test_a_name_that_looks_like_the_good_label_2026_12_26.py
test_a_page_shows_one_moment_2026_12_25.py
test_a_project_is_repaired_before_its_first_request_2026_12_26.py
test_a_report_is_one_moment_2026_12_25.py
test_a_stop_is_said_where_people_look_2026_12_25.py
test_acceleration.py
test_acceptance_admission.py
test_acceptance_auth.py
test_acceptance_backup.py
test_acceptance_body_admission.py
test_acceptance_clock.py
test_acceptance_conflicts.py
test_acceptance_disk_faults.py
test_acceptance_gpu_loss.py
test_acceptance_input.py
test_acceptance_inspection_ids.py
test_acceptance_kill_backup.py
test_acceptance_kill_exclude.py
test_acceptance_kill_import.py
test_acceptance_kill_label.py
test_acceptance_kill_operation.py
test_acceptance_kill_restore.py
test_acceptance_kill_training.py
test_acceptance_line_burst.py
test_acceptance_line_key_busy.py
test_acceptance_load.py
test_acceptance_memory.py
test_acceptance_model_import.py
test_acceptance_object_ids.py
test_acceptance_object_scope.py
test_acceptance_outbound.py
test_acceptance_rollback_2026_12_22.py
test_acceptance_route_matrix.py
test_acceptance_secrets.py
test_acceptance_service_sandbox.py
test_acceptance_worker_exit.py
test_access_history_2026_12_23.py
test_access_review.py
test_admin_folder_labels.py
test_alert_mail.py
test_allowed_folders.py
test_annotation_batch_integrity.py
test_annotation_format_class_identity.py
test_annotation_load_failure.py
test_annotation_load_source_spelling.py
test_annotation_merge_class_identity.py
test_annotation_mixed_vector_mask.py
test_annotation_path_security.py
test_annotation_recovery.py
test_annotation_save_source_spelling.py
test_annotation_save_transactions.py
test_annotation_source_encoding.py
test_annotation_training_overlay.py
test_annotation_truncated_source.py
test_anomalib_catalogue.py
test_anomaly.py
test_anomaly_evaluation_evidence.py
test_anomaly_fields_of_view.py
test_anomaly_fit_cancellation.py
test_anomaly_flagged.py
test_anomaly_flat_name_layout.py
test_anomaly_folder_case.py
test_anomaly_name_prefixes.py
test_anomaly_offline_reconstruction.py
test_anomaly_owned_evidence_output.py
test_anomaly_pixel_handoff.py
test_anomaly_session_reuse.py
test_answer_of_the_model_2026_12_25.py
test_api_endpoints.py
test_api_v2.py
test_api_v2_audit_contract.py
test_api_v2_detection.py
test_api_v2_home_operations.py
test_api_v2_label_drafts.py
test_api_v2_label_exchange.py
test_api_v2_lifecycle.py
test_api_v2_patchcore.py
test_api_v2_photo_duplicates.py
test_api_v2_prelabel.py
test_api_v2_report_cover.py
test_api_v2_reports.py
test_api_v2_segmentation.py
test_api_v2_smartlabel.py
test_api_v2_upload_controls.py
test_archive_import_worker.py
test_archive_labelset_fingerprints.py
test_archive_nested_scopes.py
test_assistant_access_changes.py
test_assistant_approval_delivery.py
test_assistant_codex_mcp.py
test_assistant_codex_permissions.py
test_assistant_codex_tools.py
test_assistant_collection_pages.py
test_assistant_commit.py
test_assistant_comparison_preview.py
test_assistant_data_boundary.py
test_assistant_decision_preview.py
test_assistant_deletions.py
test_assistant_destination.py
test_assistant_embeddings.py
test_assistant_good_label_2026_12_24.py
test_assistant_job_preview.py
test_assistant_local_provider.py
test_assistant_operation_preview.py
test_assistant_photo_edits.py
test_assistant_prelabel_preview.py
test_assistant_product_journeys.py
test_assistant_project_changes.py
test_assistant_project_removal.py
test_assistant_reading_preview.py
test_assistant_registered_labels.py
test_assistant_replies.py
test_assistant_route_metadata.py
test_assistant_settings_preview.py
test_assistant_subscription.py
test_assistant_subscription_launch.py
test_assistant_task_preview.py
test_assistant_tool_disclosure.py
test_assistant_transcript_preview.py
test_assistant_trends.py
test_assistant_write_values.py
test_audit_class_overrides.py
test_audit_data_changes.py
test_audit_data_input.py
test_audit_decision_threshold.py
test_audit_flow_score_parity.py
test_audit_inspection_csv.py
test_audit_training_setup.py
test_auto_selector_origin.py
test_automated_trials.py
test_automatic_training.py
test_automatic_training_restart.py
test_automation_catalog.py
test_automl_trainer.py
test_backend_lifespan_cleanup.py
test_backup_holds_what_it_lists_2026_12_25.py
test_backup_lock_wait_2026_12_19.py
test_backup_proof_2026_12_24.py
test_backup_restore_review_2026_12_22.py
test_backup_retry_message.py
test_backup_secrets_by_hand_2026_12_22.py
test_beginner_errors_korean.py
test_beginner_metadata_export_errors.py
test_binary_export_resources.py
test_browser_project_mode.py
test_browser_reopen.py
test_calibration_evidence.py
test_camera_preview_upgrade.py
test_candidate_before_its_answer.py
test_carried_decisions.py
test_certifying_cohort_2026_12_22.py
test_check_and_publication_2026_12_23.py
test_class_board_2026_12_24.py
test_class_rename.py
test_class_semantics.py
test_classification.py
test_classification_summary_parity.py
test_committed_store_attachment.py
test_compare_readings.py
test_comparison_compute_target.py
test_comparison_durable_jobs.py
test_comparison_fixture_input_contract.py
test_comparison_metric_export.py
test_compute_job_api.py
test_compute_label_review.py
test_compute_queue.py
test_copy_folder_mark_2026_12_24.py
test_copy_folders_follow_2026_12_23.py
test_copy_moves_2026_12_24.py
test_copy_notices_are_told_2026_12_25.py
test_copy_receipts_2026_12_22.py
test_copy_removal_question_2026_12_24.py
test_copy_retention_2026_12_22.py
test_core_cohort_recipes.py
test_core_execution_recipes.py
test_count_of_both_sides_2026_12_25.py
test_cross_task_comparison.py
test_crosscheck_admin_copy_folders_2026_12_23.py
test_crosscheck_allowed_folders_2026_12_20.py
test_crosscheck_allowed_folders_round2_2026_12_22.py
test_crosscheck_allowed_folders_round3_2026_12_22.py
test_crosscheck_astra_fix_2026_12_20.py
test_crosscheck_deploy_2026_12_22.py
test_crosscheck_drift_2026_12_20.py
test_crosscheck_evalsheet_2026_12_22.py
test_crosscheck_existing_linehard_2026_12_22.py
test_crosscheck_existing_verdict_2026_12_22.py
test_crosscheck_existing_verdictout_2026_12_22.py
test_crosscheck_explain_2026_12_20.py
test_crosscheck_explain_round2_2026_12_22.py
test_crosscheck_explain_round3_2026_12_22.py
test_crosscheck_firstday_2026_12_22.py
test_crosscheck_fixes.py
test_crosscheck_followup_2026_12_19.py
test_crosscheck_guard_2026_12_22.py
test_crosscheck_held_2026_12_28.py
test_crosscheck_join_2026_12_23.py
test_crosscheck_join_3c_2026_12_24.py
test_crosscheck_join_recheck_2026_12_23.py
test_crosscheck_join_recheck_2_2026_12_23.py
test_crosscheck_join_recheck_3_2026_12_23.py
test_crosscheck_join_recheck_4_2026_12_24.py
test_crosscheck_join_recheck_5_2026_12_24.py
test_crosscheck_join_recheck_6_2026_12_24.py
test_crosscheck_labelask_2026_12_22.py
test_crosscheck_line_round_2026_12_23.py
test_crosscheck_line_server_2026_12_22.py
test_crosscheck_linehard_2026_12_22.py
test_crosscheck_lineorig_2026_12_22.py
test_crosscheck_lineorig_round2_2026_12_22.py
test_crosscheck_linetime_2026_12_22.py
test_crosscheck_linetime_round2_2026_12_22.py
test_crosscheck_mutation_2026_12_17.py
test_crosscheck_paths.py
test_crosscheck_perf_2026_12_20.py
test_crosscheck_perf_round2_2026_12_22.py
test_crosscheck_perf_round3_2026_12_22.py
test_crosscheck_perf_round4_2026_12_23.py
test_crosscheck_perf_round5_2026_12_23.py
test_crosscheck_realdata.py
test_crosscheck_regionalign_2026_12_22.py
test_crosscheck_regionalign_round2_2026_12_22.py
test_crosscheck_resultcounts_2026_12_22.py
test_crosscheck_review_guard_2026_12_20.py
test_crosscheck_security_2026_12_17.py
test_crosscheck_verdict.py
test_crosscheck_verdict_round5_2026_12_22.py
test_crosscheck_verdict_round6_2026_12_22.py
test_crosscheck_verdict_second_2026_12_19.py
test_damaged_history_loses_no_reject_2026_12_26.py
test_damaged_results_pages_2026_12_25.py
test_data_workbench_readonly_storage.py
test_dataset_fingerprint.py
test_dataset_import_contract.py
test_dataset_import_source_authority.py
test_dataset_index_stat_identity.py
test_dataset_loaders.py
test_dataset_metadata_api.py
test_dataset_multiclass_gallery.py
test_dataset_reopen_counts.py
test_dataset_source_status.py
test_dataset_summary.py
test_dataset_usage.py
test_dataset_versions.py
test_day_one_calibration.py
test_day_one_routing.py
test_decision_store_creation.py
test_decision_summary.py
test_deleted_reject_2026_12_23.py
test_dense_auto.py
test_dense_recall_first_sorting.py
test_dense_training_receipts.py
test_designation_reasons_2026_12_25.py
test_desktop_api_auth.py
test_detection.py
test_detection_ap_contract.py
test_detection_class_index.py
test_detection_geometry_contract.py
test_detection_object_rules.py
test_detection_operating_threshold.py
test_detector_measurement_2026_12_23.py
test_device.py
test_dino_anomaly_export.py
test_dino_anomaly_runtime_contract.py
test_dino_synthetic_anomaly.py
test_dino_synthetic_training_interface.py
test_display_zone_2026_12_19.py
test_doubted_values_2026_12_26.py
test_draft_adoption_stats.py
test_draft_adoption_undo.py
test_drift_hold_paths.py
test_drift_watch.py
test_e05_conflict_identity_contract.py
test_e05_training_binding_contract.py
test_e08_backup_recovery.py
test_e08_import_recovery.py
test_e08_restore_recovery.py
test_earlier_forms_2026_12_24.py
test_earlier_good_name_by_a_photo_2026_12_26.py
test_earlier_name_of_the_good_label_2026_12_26.py
test_earlier_records_2026_12_24.py
test_edge_candidate_2026_12_27.py
test_edge_history_2026_12_27.py
test_edge_labels_2026_12_27.py
test_edge_rules_2026_12_27.py
test_edge_search_2026_12_27.py
test_embedded_label_quality.py
test_embedded_oss_packaging.py
test_embedded_search_strategy.py
test_ended_basis_compares_at_once_2026_12_25.py
test_ended_copies_leave_first_2026_12_25.py
test_ended_name_of_the_good_label_2026_12_26.py
test_engine_lazy_imports.py
test_errors_request_admission.py
test_evaluation_after_a_move_2026_12_25.py
test_evaluation_archive_scope.py
test_evaluation_by_the_frozen_photos_2026_12_25.py
test_evaluation_calibration_source.py
test_evaluation_class_roles.py
test_evaluation_files_2026_12_25.py
test_evaluation_integrity.py
test_evaluation_join.py
test_evaluation_labelset_history.py
test_evaluation_metadata_callsite_scope.py
test_evaluation_orientation_2026_12_22.py
test_evaluation_proves_its_photos_2026_12_25.py
test_evaluation_recovery.py
test_evaluation_sample.py
test_evaluation_sheet_basis.py
test_evaluation_sheets.py
test_evaluation_source_handoff.py
test_evaluation_source_overlay.py
test_evaluation_split_selection.py
test_evaluation_training_provenance.py
test_every_candidate_sees_the_region_of_its_search_2026_12_25.py
test_every_page_answers_as_the_doors_2026_12_26.py
test_every_shared_reason_ends_in_a_round_2026_12_25.py
test_evidence_outlook.py
test_execution_recipes.py
test_explanation_access_2026_12_22.py
test_export_calibration_integrity.py
test_exported_inference_verdict.py
test_extension_dino_finetune.py
test_extension_resume_snapshot.py
test_extension_resume_state.py
test_extension_root_lane_review.py
test_extension_search_reuse.py
test_extension_training_api.py
test_factory_security.py
test_factory_webhook.py
test_family_warm_start.py
test_field_evidence.py
test_field_export_layouts.py
test_field_learning_stops.py
test_field_photos_mark_a_whole_search_2026_12_25.py
test_field_tally_2026_12_24.py
test_files_leave_as_one_moment_2026_12_25.py
test_finished_apps_are_freed.py
test_finished_model.py
test_first_opinion_join_2026_12_24.py
test_first_opinion_reader_2026_12_23.py
test_first_opinion_unseen_2026_12_22.py
test_fixture_flow_integration.py
test_fixture_pose_json_parity.py
test_flow_batch_cli.py
test_flow_class_evidence.py
test_flow_class_save_validation.py
test_flow_comparison_integrity.py
test_flow_debug_cache.py
test_flow_evaluation_folder_split.py
test_flow_export_release.py
test_flow_export_target_identity.py
test_flow_package.py
test_flow_package_outcome_diagnostic.py
test_flow_package_raster_parity.py
test_flow_result_bundle.py
test_flow_review_guardrails.py
test_flow_runtime_cancellation.py
test_flow_runtime_process.py
test_flow_truth_from_labels.py
test_flow_workspace_upgrade.py
test_flowchart_drafts.py
test_flowchart_editable_graph.py
test_flowchart_engine.py
test_flowchart_execution_target.py
test_flowchart_flow_contract.py
test_flowchart_model_verification.py
test_flowchart_partial_cancel.py
test_flowchart_typed_completion.py
test_folder_grants_upgrade_2026_12_22.py
test_foundation_labeling.py
test_foundation_labeling_api.py
test_foundation_real_models.py
test_frozen_canonical_main_startup.py
test_frozen_openvino_discovery.py
test_frozen_package_dispatch.py
test_geometry_flow_completion.py
test_getitune_cuda.py
test_getitune_journey.py
test_good_label_change_waits_for_nobody_2026_12_24.py
test_good_label_readers_2026_12_24.py
test_good_label_unread_2026_12_25.py
test_good_label_waiting_2026_12_24.py
test_gpu_pool.py
test_grouped_dataset_views.py
test_held_files_2026_12_27.py
test_held_out_outlook_2026_12_22.py
test_held_out_replay_fallback.py
test_history_belongs_together_2026_12_26.py
test_history_entries_2026_12_24.py
test_history_entries_b_2026_12_24.py
test_history_entries_c_2026_12_24.py
test_history_entries_d_2026_12_24.py
test_history_entries_line_2026_12_24.py
test_hold_reasons_across_paths.py
test_home_retrain.py
test_index_fill_2026_12_27.py
test_industrial_adapters.py
test_input_preparation.py
test_inspection_carry.py
test_inspection_device.py
test_inspection_execution_choice.py
test_inspection_history.py
test_inspection_region.py
test_inspection_runs.py
test_inspection_shutdown_2026_12_26.py
test_inspection_throughput_equivalence.py
test_inspection_tiles.py
test_inspection_waits_for_its_file_2026_12_25.py
test_installer_first_day.py
test_intake_lineage.py
test_interrupted_copies_2026_12_23.py
test_isolated_worker_imports.py
test_iteration_switches.py
test_join_admin_2026_12_26.py
test_join_copy_folders_2026_12_23.py
test_join_fixes_2026_12_23.py
test_join_labels_2026_12_26.py
test_join_repaired_copies_2026_12_24.py
test_join_secondlabel_2026_12_26.py
test_kept_line_photos.py
test_korean_condition_vlm.py
test_label_candidate_api.py
test_label_candidate_constraints.py
test_label_format_audit_2026_12_19.py
test_label_names_2026_12_25.py
test_label_quality.py
test_label_quality_immutable_basis.py
test_label_requests.py
test_label_suggestions.py
test_label_twins_2026_12_25.py
test_labeling_ai.py
test_labeling_loop_composition.py
test_labeling_workflow_features.py
test_labelme_detection_preparation.py
test_labelset_blank_name_boundary.py
test_last_question_before_a_copy_2026_12_25.py
test_later_results_2026_12_25.py
test_ledger_follows_2026_12_23.py
test_ledger_without_records_2026_12_25.py
test_legacy_decision_projection.py
test_legacy_model_inputs.py
test_line_answers_2026_12_22.py
test_line_capture_2026_12_22.py
test_line_capture_evidence.py
test_line_commissioning.py
test_line_confirmation_join_2026_12_24.py
test_line_dispute_2026_12_24.py
test_line_first_reject_2026_12_22.py
test_line_inference.py
test_line_join_2026_12_23.py
test_line_key_review.py
test_line_originals.py
test_line_originals_ledger.py
test_line_pass_not_released_2026_12_22.py
test_line_pass_stop_2026_12_22.py
test_line_photo_needs_a_look_2026_12_25.py
test_line_photo_parts.py
test_line_photos_and_first_opinions_2026_12_25.py
test_line_prerequisites_2026_12_22.py
test_line_replay.py
test_line_resend_c5_c10_2026_12_22.py
test_line_timing.py
test_line_unjudgeable_photo_2026_12_22.py
test_listed_files_2026_12_28.py
test_listed_use.py
test_local_host_body_limit.py
test_local_host_client.py
test_local_host_grants.py
test_local_host_launcher.py
test_local_host_linked_sources.py
test_local_host_remote.py
test_local_host_remote_assistant.py
test_local_host_revocation.py
test_local_host_routes.py
test_local_host_selection_identity.py
test_local_host_snapshot_writer.py
test_local_host_staging.py
test_local_location_identity.py
test_local_location_recovery.py
test_local_project_assets.py
test_local_trace.py
test_local_training_process.py
test_local_web_app.py
test_local_web_backup_restore.py
test_local_web_cli.py
test_local_web_projects.py
test_local_web_state.py
test_lost_ledger_2026_12_27.py
test_m12_e2e_integration.py
test_m1_pipeline.py
test_manual_earlier_copies_2026_12_25.py
test_many_photos_are_compared_in_a_job_2026_12_25.py
test_map_content_2026_12_23.py
test_mask_exchange.py
test_masked_frozen_photos_2026_12_25.py
test_may_inspect_2026_12_25.py
test_member_allowances.py
test_metadata_annotation_integration.py
test_migration_guard_writer_ownership.py
test_migration_sqlite_lifetime.py
test_migration_writer_snapshot_order.py
test_missed_count_surfaces.py
test_missed_evidence.py
test_misses_before_good_label_2026_12_24.py
test_mixed_comparison_truth.py
test_model_binding_2026_12_22.py
test_model_bundle_2026_12_22.py
test_model_catalog.py
test_model_comparisons.py
test_model_deployments.py
test_model_files_and_the_pass_folder_2026_12_25.py
test_model_files_at_a_start_2026_12_23.py
test_model_files_unreadable_2026_12_27.py
test_model_fingerprint_2026_12_22.py
test_model_fixture.py
test_model_identity_after_a_move_2026_12_24.py
test_model_input_orientation_2026_12_22.py
test_model_lifecycle_evidence.py
test_model_use.py
test_model_without_the_good_class_2026_12_26.py
test_multiclass_label_inference.py
test_names_of_deleted_labels_2026_12_25.py
test_native_compiler_optional_tool_exclusions.py
test_nested_detection_import.py
test_new_user_access.py
test_no_page_compares_photos_2026_12_25.py
test_no_project_waits_for_another_2026_12_25.py
test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py
test_no_training_fetches_a_file.py
test_normal_label_revision.py
test_normal_label_upgrade.py
test_notice_fields_2026_12_23.py
test_notice_follow_2026_12_23.py
test_numeric_preparation.py
test_ocr_family.py
test_offline_bundle.py
test_offline_license_wheels.py
test_offline_model_reconstruction.py
test_older_anomaly_inputs_after_a_move_2026_12_24.py
test_older_file_loses_no_reject_2026_12_25.py
test_older_inspection_file_2026_12_25.py
test_one_checked_reading_2026_12_25.py
test_one_project_stops_no_start_2026_12_23.py
test_one_record_stops_no_map_2026_12_23.py
test_one_verdict_at_every_exit.py
test_one_watch_per_folder_2026_12_24.py
test_only_the_learned_good_class_passes_2026_12_26.py
test_open_request_2026_12_24.py
test_open_totals_2026_12_23.py
test_openvino_output_axis.py
test_openvino_runtime.py
test_operating_model.py
test_operations_criterion.py
test_operations_stage2.py
test_opinions_2026_12_22.py
test_optional_installation.py
test_orientation_check_in_background_2026_12_23.py
test_owned_comparison_fixture_snapshot.py
test_p04_training_api.py
test_papers_first_page_2026_12_24.py
test_parent_selector_summary.py
test_pass_copy_place_2026_12_22.py
test_pass_copy_publications_2026_12_22.py
test_pass_cutoff_strict.py
test_pass_line_2026_12_23.py
test_pass_progress.py
test_patch_classification.py
test_patchcore_policy.py
test_per_verdict_copy_files_2026_12_23.py
test_photo_catalogue_creation.py
test_photo_check_2026_12_22.py
test_photo_hold_gap_2026_12_22.py
test_photo_input_safety.py
test_photo_pixels.py
test_photo_tiles.py
test_polish_safety.py
test_portable_capture_policy_runtime.py
test_precision_cohort_contract.py
test_pretrained_backbone_adapters.py
test_pretrained_file_list.py
test_private_qa_fixtures.py
test_product_data_api.py
test_product_data_workbench.py
test_product_delivery.py
test_product_training_workflow.py
test_progress_estimate.py
test_project_activation_race.py
test_project_annotation_isolation.py
test_project_archive.py
test_project_archive_runtime_locks.py
test_project_creation_rule.py
test_project_file_availability.py
test_project_labelsets.py
test_project_migration.py
test_project_roles.py
test_project_settings_reload.py
test_project_update_registration.py
test_project_workspace.py
test_provenance.py
test_pyinstaller_command_boundary.py
test_python_compatibility.py
test_qa_regressions.py
test_quality_default_classifier.py
test_quality_real_data.py
test_quality_review_share.py
test_queue_in_parts_2026_12_25.py
test_quiet_ledger_2026_12_23.py
test_raw_records_tell_no_waiting_pass_2026_12_25.py
test_reading_accuracy_rounding.py
test_reason_of_the_photo.py
test_recheck_reasons_2026_12_23.py
test_record_recovery_2026_12_23.py
test_records_keep_what_judged_2026_12_25.py
test_region_hidden.py
test_region_segmentation_copy_2026_12_25.py
test_registered_cpu_member_exit.py
test_registered_folder_intake.py
test_reject_taken_back_stays_so_2026_12_26.py
test_rejected_picture_elsewhere_2026_12_25.py
test_release_backend_acceptance_lifecycle.py
test_release_delivery.py
test_release_gate.py
test_released_folder_copies_2026_12_22.py
test_replaced_copy_2026_12_25.py
test_report_flow_contract.py
test_restore_ends_carried_passes_2026_12_23.py
test_result_agreement_2026_12_25.py
test_result_input_sizes.py
test_retention_preview_binding.py
test_return_copies_2026_12_24.py
test_return_copy_findings.py
test_return_unknown_copies_2026_12_25.py
test_return_waiting_pass_2026_12_24.py
test_review_astra_walk_2026_12_19.py
test_review_claims.py
test_review_claude_allowed_folders_2026_12_22.py
test_review_claude_explain_2026_12_22.py
test_review_claude_guard_2026_12_22.py
test_review_claude_perf_2026_12_22.py
test_review_confirm_binding_2026_12_19.py
test_review_counts.py
test_review_firstuser_2026_12_19.py
test_review_flow_lifecycle.py
test_review_gemini_recheck_guidance_2026_12_22.py
test_review_guard_carry_2026_12_22.py
test_review_pace_2026_12_20.py
test_review_realdata_fixes_2026_12_18.py
test_review_security_fixes_2026_12_17.py
test_review_security_second_2026_12_19.py
test_review_upgrade.py
test_review_verdict_fixes_2026_12_18.py
test_review_verdict_fourth_2026_12_19.py
test_review_verdict_fourth_fixes_2026_12_20.py
test_review_verdict_third_2026_12_19.py
test_rollback_set_aside_2026_12_22.py
test_round6_cut_2026_12_23.py
test_runtime_budget.py
test_runtime_budget_publication.py
test_runtime_deadline_admission.py
test_runtime_deadline_identity.py
test_runtime_deadline_tree.py
test_runtime_lifecycle_review.py
test_runtime_optimization_api.py
test_runtime_precision_approval.py
test_runtime_release_evidence.py
test_runtime_workspace_retention.py
test_same_name_2026_12_25.py
test_same_photos_same_split_2026_12_27.py
test_sample_project.py
test_scale_acceptance.py
test_search_after_a_failed_candidate.py
test_search_the_server_chooses.py
test_second_check_draw_2026_12_22.py
test_second_label_2026_12_24.py
test_second_label_answers_2026_12_24.py
test_second_opinion_in_review_2026_12_23.py
test_second_person_and_older_file_2026_12_26.py
test_second_reject_holds_2026_12_25.py
test_secondcheck_undo_2026_12_24.py
test_seen_values_2026_12_24.py
test_segmentation.py
test_segmentation_mask_folder_classes.py
test_segmentation_timing_session.py
test_select_tests.py
test_selected_core_cohort_task.py
test_server_care_2026_12_22.py
test_server_care_systemd_2026_12_22.py
test_server_certificate.py
test_server_setup.py
test_service_browser_origins.py
test_service_ci_dependencies.py
test_service_e02.py
test_service_e03.py
test_service_e04.py
test_service_e05.py
test_service_e07.py
test_service_failure_matrix.py
test_service_file_identity.py
test_service_image_path_alias.py
test_service_joint_augmentation.py
test_service_legacy_impact.py
test_service_release_eligibility.py
test_service_s0_06.py
test_service_s0_08.py
test_service_s1_01.py
test_service_s1_02.py
test_service_s1_03.py
test_service_s1_04.py
test_service_s1_05.py
test_service_s1_06.py
test_service_s1_07.py
test_service_s1_08.py
test_service_s1_09.py
test_service_s1_10.py
test_service_s1_10_types.py
test_service_s2_01.py
test_service_s2_05_no_branch.py
test_service_s2_07.py
test_service_s2_09.py
test_service_s3_01.py
test_service_s3_01_annotations.py
test_service_s3_01_archive.py
test_service_s3_01_corrupt_gallery.py
test_service_s3_01_import_api.py
test_service_s3_01_import_job.py
test_service_s3_01_index.py
test_service_s3_01_index_annotations.py
test_service_s3_06.py
test_service_s3_07.py
test_service_s3_08.py
test_service_s3_08_extensions.py
test_service_s3_10.py
test_service_s4_01_legacy.py
test_service_s4_01_provenance.py
test_service_s4_02_legacy.py
test_service_s4_04_legacy.py
test_service_s4_04_selection.py
test_service_s4_05_calibration.py
test_service_s5_07.py
test_service_s5_09.py
test_service_s6_01.py
test_service_s6_05.py
test_service_s6_07.py
test_service_s6_11.py
test_service_score_contract.py
test_service_text_encoding.py
test_settled_agreement_2026_12_23.py
test_sf_train_device.py
test_sf_train_measured.py
test_sf_train_waiting.py
test_shared_accounts.py
test_shared_security_review.py
test_shared_web_review.py
test_shown_photo_2026_12_22.py
test_shutdown_private_registry_publication.py
test_single_photo_door_2026_12_25.py
test_smallest_defect_2026_12_24.py
test_smartlabel_cold_start.py
test_source_annotation_failure_binding.py
test_source_ci_model_lanes.py
test_source_coco_relative_paths.py
test_source_mask_annotations.py
test_split_record_2026_12_22.py
test_split_seed_order.py
test_split_training_contract.py
test_sqlite_schema.py
test_sqlite_wal.py
test_start_folders_2026_12_24.py
test_stateless_graph_2026_12_23.py
test_stop_numbers_2026_12_23.py
test_storage_waits_2026_12_24.py
test_stored_misses_2026_12_24.py
test_stored_values_2026_12_26.py
test_studio_cli.py
test_studio_cli_integration.py
test_studio_cli_workflow.py
test_task_gallery.py
test_team_account_security.py
test_team_account_storage.py
test_team_addresses.py
test_team_assistant.py
test_team_contents_names_2026_12_23.py
test_team_data.py
test_team_data_api.py
test_team_model_workflow.py
test_team_operational_storage.py
test_team_relocation.py
test_team_restore_decisions.py
test_team_restore_photos.py
test_team_restore_receipts.py
test_team_server.py
test_team_smoke_catalogue.py
test_team_sso.py
test_team_sso_attacks.py
test_template_checkpoint_classes.py
test_test_store_isolation.py
test_today_model_action.py
test_trainer_native_anomaly_payload.py
test_training_after_a_move_2026_12_25.py
test_training_cancel_before_launch.py
test_training_center_recovery.py
test_training_completion_publication.py
test_training_engine.py
test_training_failure_wording.py
test_training_from_nothing.py
test_training_inventory_parity.py
test_training_memory_2026_12_27.py
test_training_preparation_cancellation.py
test_training_progress_history.py
test_training_receipt_recovery.py
test_training_recipes_isolated.py
test_training_review_regressions.py
test_training_rounds.py
test_training_rounds_engine.py
test_training_runtime_budget.py
test_training_state_in_project_list.py
test_training_status_observation.py
test_unclear_answers_hold_2026_12_25.py
test_undo_recorded_as_disagreement.py
test_unmatched_records_2026_12_23.py
test_unmatched_withheld_2026_12_25.py
test_unproven_side_values_2026_12_22.py
test_unread_notices_2026_12_23.py
test_unreadable_action_2026_12_25.py
test_unreadable_evidence_2026_12_23.py
test_unreadable_files_2026_12_24.py
test_unreadable_results_2026_12_25.py
test_unsupported_good_2026_12_24.py
test_upgrade_authorization.py
test_upgrade_changes_2026_12_23.py
test_upgrade_comparison.py
test_upgrade_first_start_2026_12_23.py
test_upgrade_opinions_corpus.py
test_upgrade_precheck_unread_2026_12_24.py
test_upgrade_return_2026_12_22.py
test_upgrade_return_losses_2026_12_24.py
test_upgrade_settings_2026_12_22.py
test_upright_everywhere_2026_12_22.py
test_v2_data_readiness.py
test_v2_drift.py
test_v2_enhancement.py
test_v2_evaluation_charts.py
test_v2_explanations.py
test_v2_field_learning.py
test_v2_hardening_contract.py
test_v2_label_import_duplicates.py
test_v2_label_import_matching.py
test_v2_label_io_round_trip.py
test_v2_label_queue.py
test_v2_model_kinds.py
test_v2_model_manifests.py
test_v2_model_timing.py
test_v2_operation_trends.py
test_v2_oriented.py
test_v2_photo_organize.py
test_v2_photo_work.py
test_v2_queue_reservations.py
test_v2_synthetic_defects.py
test_v2_training_curves.py
test_v2_training_failures.py
test_v2_training_options.py
test_verdict_enumeration.py
test_verdict_legacy_upgrade.py
test_verdict_merge_2026_12_22.py
test_verdict_round5_fixes_2026_12_22.py
test_verdict_settlement_2026_12_20.py
test_version_metadata_registration.py
test_visa_benchmark_inputs.py
test_waiting_inspection_says_so_2026_12_25.py
test_waiting_pass_outputs_2026_12_22.py
test_waiting_passes_have_a_place_2026_12_25.py
test_warm_start.py
test_watch_intake.py
test_watch_replaced_photos.py
test_watch_rule_2026_12_23.py
test_weak_model_no_pass_2026_12_25.py
test_web_api_generator.py
test_websocket_telemetry.py
test_whole_flow_approval.py
test_whole_flow_evaluation.py
test_whole_flow_runtime_review.py
test_withdrawn_history.py
test_workflow_impact.py
test_workflow_impact_connection_lifetime.py
test_workflow_lifecycle.py
test_yolox_scratch_start.py
test_zero_escape_exporter.py
test_zero_escape_label_semantics.py
```

### 연동 · `integrations/tests` 36개

```text
test_client.py
test_collector.py
test_commission.py
test_commission_timing.py
test_crosscheck.py
test_crosscheck_line_2026_12_20.py
test_crosscheck_line_2026_12_22.py
test_crosscheck_line_round_2026_12_23.py
test_doctor.py
test_families.py
test_faults.py
test_gige.py
test_handshake.py
test_install.py
test_line_reasons.py
test_line_sequences.py
test_measure.py
test_mqtt_output.py
test_no_pass.py
test_no_photo_lost.py
test_opcua_security.py
test_part_code.py
test_protocols.py
test_received_result.py
test_reinstall_2026_12_22.py
test_replay.py
test_review_claude_line_2026_12_22.py
test_review_commission_2026_12_19.py
test_review_line_windows_2026_12_18.py
test_review_mqtt_code_2026_12_19.py
test_rtsp.py
test_server_reasons.py
test_soak.py
test_spool_hold.py
test_windows.py
test_windows_scripts.py
```

### mvr 공개 실행에서 제외한 백엔드 · `backend/tests` 20개

```text
test_crosscheck_assistant_door_2026_12_25_names.py
test_crosscheck_deletion_2026_12_24.py
test_crosscheck_deletion_recheck_2026_12_24.py
test_crosscheck_deletion_recheck_2_2026_12_24.py
test_crosscheck_explain_merge_2026_12_28.py
test_crosscheck_good_label_seams_2026_12_26.py
test_crosscheck_integration_repairs_2026_12_27.py
test_crosscheck_rounds_sixth_2026_12_26.py
test_review_security_third_2026_12_22.py
test_review_security_third_c_au_manual_a_mounted_2026_12_23.py
test_review_security_third_c_fx_evalinput_1_2026_12_23.py
test_review_security_third_c_fx_verdictout_1_2026_12_23.py
test_review_security_third_ft_adminops_1_2026_12_22.py
test_review_security_third_ft_upgradecmp_1_2026_12_22.py
test_review_security_third_fx_linehard_1_2026_12_22.py
test_review_security_third_fx_verdictout_1_2026_12_22.py
test_review_security_third_rc_explain_1_2026_12_22.py
test_review_security_third_rc_guard_1_2026_12_22.py
test_review_security_third_rc_line_1_2026_12_22.py
test_review_security_third_rc_perf_1_2026_12_22.py
```

### 가상 서버 · `web/e2e` 109개

```text
acceleration.spec.ts
admin-frame.spec.ts
admin-setup.spec.ts
adopt.spec.ts
alert-mail.spec.ts
apply.spec.ts
assist.spec.ts
assistant-local.spec.ts
assistant-start.spec.ts
calibration.spec.ts
clock-independence.spec.ts
compare-photos.spec.ts
contracts-capture.spec.ts
contracts.spec.ts
contracts3-capture.spec.ts
contracts3.spec.ts
copy-folder-hold.spec.ts
copy-result.spec.ts
crosscheck-explain-2026-12-20.spec.ts
crosscheck-review-guard.spec.ts
crosscheck-verdict-second.spec.ts
data-ux.spec.ts
design-capture.spec.ts
designated-uncompared.spec.ts
drift-watch.spec.ts
editor-history.spec.ts
editor-input.spec.ts
editor-layout.spec.ts
enhancement.spec.ts
evaluation-charts.spec.ts
evidence-capture.spec.ts
evidence.spec.ts
exchange.spec.ts
explanation.spec.ts
field-evidence-capture.spec.ts
field-evidence.spec.ts
field.spec.ts
folder-choice.spec.ts
held-files.spec.ts
help-report.spec.ts
install-guidance.spec.ts
label-confirmation.spec.ts
label-drafts.spec.ts
label-quality.spec.ts
lifecycle.spec.ts
line.spec.ts
lost-connection.spec.ts
low-window.spec.ts
manual-capture-assistant.spec.ts
manual-capture-calibration.spec.ts
manual-capture-organize.spec.ts
manual-capture-progress.spec.ts
manual-capture-region.spec.ts
manual-capture-report.spec.ts
manual-capture.spec.ts
model-names.spec.ts
narrow.spec.ts
operation-notices.spec.ts
operation.spec.ts
organize.spec.ts
orientation.spec.ts
oriented.spec.ts
pass-state.spec.ts
photo-screen-toast.spec.ts
photo-work.spec.ts
prelabel.spec.ts
progress-time.spec.ts
project-access.spec.ts
project-header.spec.ts
reading-draft.spec.ts
reading.spec.ts
region-lost.spec.ts
region.spec.ts
result-decision.spec.ts
result-fixes.spec.ts
result-notices.spec.ts
review-claude-guard.spec.ts
review-dwell.spec.ts
review-photo.spec.ts
review-state.spec.ts
review-steady.spec.ts
review-volume.spec.ts
round2-capture.spec.ts
round2-measure.spec.ts
routing.spec.ts
run-page.spec.ts
same-place.spec.ts
sb-notice.spec.ts
sb-region.spec.ts
sb-start.spec.ts
second-check.spec.ts
server-care.spec.ts
sf-admin.spec.ts
sf-train.spec.ts
smoke.spec.ts
stage-pages.spec.ts
stage.spec.ts
stopped-inspection.spec.ts
synthetic.spec.ts
toast-bars.spec.ts
today.spec.ts
train.spec.ts
training-curves.spec.ts
training-failure-wording.spec.ts
training-state.spec.ts
trends.spec.ts
undo-keys.spec.ts
viewer.spec.ts
work-layout.spec.ts
```

### 팀 서버 · `web/e2e-team` 44개

```text
accounts.spec.ts
admin-setup.spec.ts
allowed-folders.spec.ts
certificate.spec.ts
class-board.spec.ts
crosscheck-guard.spec.ts
first-guide.spec.ts
good-label.spec.ts
held-watch.spec.ts
help.spec.ts
label-claim.spec.ts
label-confirmation.spec.ts
label-correction.spec.ts
label-quality.spec.ts
line-resume.spec.ts
line-review.spec.ts
manual-capture.spec.ts
open-totals.spec.ts
photo-work.spec.ts
recheck-reasons.spec.ts
rehearsal.spec.ts
reopen.spec.ts
review-claude-guard.spec.ts
review-pace-read.spec.ts
review-waiting.spec.ts
roles.spec.ts
sb-signin.spec.ts
second-check-switch.spec.ts
second-check-undo.spec.ts
second-check.spec.ts
second-label-answers.spec.ts
second-label-marks.spec.ts
second-label.spec.ts
server-care.spec.ts
sf-admin.spec.ts
shared-test.spec.ts
signin.spec.ts
sso.spec.ts
stage-settle.spec.ts
start-join.spec.ts
team-start.spec.ts
team.spec.ts
undo-keys.spec.ts
waiting-pass.spec.ts
```

### 실제 서버 · `web/e2e-http` 112개

```text
acceleration.spec.ts
admin-recovery.spec.ts
admin-setup.spec.ts
alert-mail.spec.ts
allowed-folders.spec.ts
apply.spec.ts
assist-orders.spec.ts
assist.spec.ts
backup-status.spec.ts
calibration.spec.ts
class-board.spec.ts
contracts.spec.ts
criterion-change.spec.ts
criterion-restriction.spec.ts
crosscheck-drift.spec.ts
data-readiness.spec.ts
designate-field-comparison.spec.ts
downloads.spec.ts
editor-history.spec.ts
enhancement.spec.ts
evaluation-charts.spec.ts
evaluation-figures.spec.ts
evaluation-sheet.spec.ts
exchange.spec.ts
explanation.spec.ts
field.spec.ts
first-day.spec.ts
folders.spec.ts
good-label-unread.spec.ts
input-upgrade.spec.ts
journey.spec.ts
label-box-arrival.spec.ts
label-confirm.spec.ts
label-confirmation.spec.ts
label-drafts-capture.spec.ts
label-drafts.spec.ts
label-io.spec.ts
label-names.spec.ts
label-quality.spec.ts
label-timing.spec.ts
label-tools.spec.ts
lifecycle.spec.ts
line-confirm-click.spec.ts
line-example.spec.ts
line-keys.spec.ts
line-originals.spec.ts
line-response.spec.ts
line-review.spec.ts
line.spec.ts
missed-counts.spec.ts
model-description.spec.ts
model-selection.spec.ts
named-result.spec.ts
ocr.spec.ts
operation-after-changes.spec.ts
operation-reentry.spec.ts
operation-review-order.spec.ts
operation-samples.spec.ts
operation-unprocessed.spec.ts
operation.spec.ts
operations-retry.spec.ts
organize.spec.ts
oriented.spec.ts
pass-progress.spec.ts
patch.spec.ts
photo-import-checks.spec.ts
photo-work.spec.ts
prelabel.spec.ts
progress-time.spec.ts
proposal-boxes.spec.ts
queue-recovery.spec.ts
reading-draft.spec.ts
region.spec.ts
reject-stop.spec.ts
report-cover.spec.ts
result-correction.spec.ts
result-fixes.spec.ts
result-line.spec.ts
result-model-use.spec.ts
review-pace.spec.ts
review-photo.spec.ts
review-state.spec.ts
routing.spec.ts
sb-training.spec.ts
score-histogram.spec.ts
setting-criteria.spec.ts
sf-admin.spec.ts
sf-train.spec.ts
shared-test.spec.ts
stage-pages.spec.ts
start-folders.spec.ts
start-rows.spec.ts
status-reads.spec.ts
storage-admin.spec.ts
storage-refusal.spec.ts
synthetic.spec.ts
today-aggregate.spec.ts
today-single.spec.ts
training-curves.spec.ts
training-facts.spec.ts
training-failure.spec.ts
training-history.spec.ts
training-navigation.spec.ts
training-retry.spec.ts
training-rounds.spec.ts
training-sample.spec.ts
training.spec.ts
trends.spec.ts
upgrade-check.spec.ts
viewer.spec.ts
watch-markers.spec.ts
work-layout.spec.ts
```


</details>
