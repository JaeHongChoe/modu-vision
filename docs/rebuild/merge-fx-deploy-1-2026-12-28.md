# 설치와 복원 통합 기록 · 2026-12-28

최종 제품 커밋은 `42da0a0a76951c6a43c828a5775619159044002f`다. 공통 트리 `b60685c470`을 합친 뒤 설치 서비스의 쓰기 제한, 인증서 등록, 일시 정지 중 도착한 파일의 대기 화면이 모두 통과했다. 복원 전 합격과 분류 결과의 통보를 보류한다. 두 사람의 합의로 보류를 푸는 호출 한 줄과 관련 시험 세 건은 통합 담당자에게 남겼다.

| 확인 범위 | 실행 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---|---:|---:|---:|---:|
| 저널 수정 후 재현 시험 | `mvr` | 2 | 0 | 0 | 0 |
| 저널 수정 후 공개 제외 20개 파일 | `mvr` | 190 | 0 | 16 | 0 |
| 저널 수정 직전 관련 백엔드 545개 파일 | `mvg pytest 52285143787` | 16,253 | 1 | 147 | 68 |
| 웹 단위 시험 | `mvr` | 2,986 | 0 | 0 | 0 |
| 가짜 서버 | `mvr` | 438 | 0 | 0 | 27 |
| 팀 서버 두 차례 합계 | `mvr` | 135 | 0 | 0 | 1 |
| 실제 백엔드 브라우저 | `mvr` | 368 | 0 | 0 | 1 |
| 새 공통 트리 병합 전 연동 | `mvr` | 710 | 0 | 0 | 47 |

저널을 수정한 뒤 같은 545개 파일을 실행한 `mvg pytest 52302747403`은 인계 시점에 실행 중이다. 백업·복원, 동시 쓰기, `test_team_contents_names_2026_12_23.py`, `test_one_verdict_at_every_exit.py`를 포함한다. 통합 담당자가 결과를 확인한다. 웹 검증은 마지막 웹 코드가 들어 있는 `7eaf4326c`에서 마쳤다. 이후 변경은 백업 시 저널 처리와 재현 시험뿐이다.

처음 기준은 `92f6dacbc`다. `2740714da`를 `77c87af17b`에서, 실행 중인 저장소의 백업 시험 `5bd69a4f1`을 `f594dd43a7`에서 합쳤다. 설치된 서비스의 백업은 서비스를 먼저 멈춘다. 실행 중 쓰기 시험은 백업 함수와 별도로 동작하는 계정 도구가 동시에 쓰는 경우까지 다룬다.

## 병합할 때 정한 사항

처음 병합에서 30개 파일 76곳이 충돌했다. 공통 트리의 함수와 화면 구성을 유지하고 아래 동작을 반영했다.

- 주석·흐름도·보고서·내보내기 모듈을 불러오는 것만으로 설치 폴더에 디렉터리를 만들지 않는다.
- 설치 프로그램의 GPU와 폴더 검사는 유지했다. 여러 접속 주소와 인증서 이름 처리는 공통 트리를 따랐다. `deploy/self-signed-cert`를 그대로 둬 갱신 실패 시 현재 인증서와 키를 지우지 않는다.
- 기본 설정의 운영체제에서 먼저 설치한다. 서비스 단위에 `ProtectKernelModules`를 추가하지 않았다.
- 쓰기 제한 시험 결과를 등록한 서비스와 함께 저장한다. 관리 요약은 등록 당시 적용, 미적용, 제한 없이 등록, 확인 불가를 구분한다. 실행 중에 다시 측정하는 값은 아니다.
- 학습용 CUDA 환경이 요구하는 cuDNN 패키지를 유지하고, 검사만 GPU에서 하는 환경에는 검사 쪽 패키지만 설치한다. 중복 설치를 정리한 뒤 실제로 불러온 라이브러리 버전도 대조한다.
- 복원 중 표시와 가중치 승인 대기 표시가 하나라도 있으면 백업을 거절한다. 승인 대기 표시는 백업에서 제외한다. 이 기준 트리에는 `drift-watch.sqlite`가 없다.
- 복원 때 통보 수신 주소와 서명 암호를 제거한다. 수신처가 있었던 프로젝트의 판정과 알림은 주소를 다시 등록하거나 통보를 끝낼 때까지 대기한다.
- 복원 완료 뒤 백업 기준 시각과 이후 판정 누락을 알린다. 백업으로 복귀할 때도 같은 안내를 남긴다. 보관 사본과 백업 모두 실제 교체 때 판정과 대기 사진을 표시하고 통보 순번과 사진 번호를 올린다. 복원 기록의 완료 시각도 교체 시각으로 적는다.
- 복원 뒤 통보의 수정 번호는 교체 시각과 기존 수정 번호, 이전 복원의 하한 중 가장 큰 값보다 48시간 앞에서 시작한다. 다음 사진 번호는 백업에 남은 다음 번호와 앞선 복원의 하한 중 큰 값에서 1천만을 더한다.
- 바뀐 판정의 재시도와 복원 뒤 정정은 새 전송 번호와 새 판정 순번을 함께 얻는다. 백업에서 대기하던 같은 사진·모델·판정의 합격 또는 같은 분류 결과는 원래 순번과 전송 번호를 지켜 이후의 불합격을 덮지 않는다.
- 판정문 한 행을 UTF-8로 읽지 못해도 다른 기록을 계속 비교하고 복원한다. 손상된 행을 정상으로 세지 않는다.
- 복원 뒤 첫 확인 때 이미 있던 파일은 이름 변경 방식에서도 연결 없이 복사한다. 두 번째 검사에서도 기다린다. 대기 복사본과 교체된 사진도 새 복원이나 중지 때 보류와 사진 번호 하한을 따른다.
- 감시 폴더를 읽는 동안 대기 시간 초과, 교체된 사진의 접수, 사본 확보를 비롯해 각 저장 직전에 일시 중지를 확인한다. 중지로 끝낼 때는 묻지 않는다. 중단된 저장의 새 복사본만 지우고, 이미 확정된 사진의 연결 해제와 판정 기록은 마친다.
- 일시 정지 때 확보한 사본을 버리는 경우와 중지로 대기 사본을 접수하는 경우를 나눠 시험했다. 보관한 사본과 교체로 없어진 사진의 번호는 모두 `_new_photo`에서 정한다. 정지 중 새로 확정하지 못한 판정 기록은 중지할 때 채운다.
- 재검 목록의 세 충돌은 모두 공통 트리를 따랐다. R96에서 라인 항목의 조회와 표시만 확장했다. 보류된 라인 판정은 운영 현황에서 이름·판정 번호를 보고 재검을 연다. 사진 없는 합격은 부품 확인과 기록이 필요하다.
- 계정과 일반 저장소는 SQLite 백업 기능으로 행 번호까지 유지한다. 복사가 끝난 본체에 임시 저널을 추가하지 않는다. 비밀 정보를 지우는 저장소는 기존 정리 절차를 거친다. 일반 저장소가 데이터베이스로 열리지 않으면 이름을 알리고 파일을 보존한다.
- 백업 시점에 합격을 보류하는 사유가 있으면 그 라인 사진을 남긴다. 마지막 성공 백업의 사진 누락 경고에는 프로젝트 이름과 ID를 적고 관리 요약에도 표시한다.
- `team_restore._shown_time`과 `deploy/install-lock`은 호스트의 현지 시각을 쓴다. 복귀 시각 안내도 같은 기준이다. 시간대 통합과 R110 a·R81은 다음 작업에 남긴다.

## 두 사람 확인에서 남은 작업

`review_queue._agreements`에서 합의가 저장된 직후 `decision_records.agreement_stored`를 부르는 한 줄은 통합 담당자가 넣는다. 그전에는 합의로 보류가 풀리지 않는다. 다음 세 경우에만 `xfail(strict=True)`를 붙였다. 사유는 `waits for the agreement's line`이다.

- `backend/tests/test_restored_passes_2026_12_24.py::test_a_person_who_decides_a_held_record_ends_the_hold[the second of two]`
- `backend/tests/test_restored_passes_2026_12_24.py::test_an_agreement_ends_the_hold_only_while_it_stands`
- `backend/tests/test_restored_passes_2026_12_24.py::test_an_agreement_that_is_stored_is_told_once[restored]`

합의 저장 호출을 넣을 때 위 파일 186행의 `needs_agreement` 정의와 189행·271행·320행의 표시만 함께 지운다. 첫 번째 시험의 다른 두 조건과 마지막 시험의 `ordinary`는 지금도 보통 시험이다. 이 병합에서 추가한 엄격한 예상 실패는 위 3건이 전부다. `count-marks.py`로 `42da0a0a7`과 `b60685c470`을 비교하면 변경 파일에서 조건부 건너뜀은 31곳, 시험 안의 호출은 7곳, 예상 실패 표시는 9곳이다. 공통 트리에서 온 4곳을 뺀 5곳이 이 세 시험의 표시다. 매개변수 표시는 바깥 장식자와 안쪽 표시를 각각 센다. 동시 백업 시험에는 남은 예상 실패가 없다.

<details>
<summary>합의와 별개로 공통 트리에서 유지한 집계·필터 시험의 엄격한 예상 실패 (30건)</summary>

`test_one_verdict_at_every_exit.py`의 `STILL_OPEN`은 합의 호출을 넣을 때 해제하지 않는다. 이 파일에서 이번에 추가한 백업 대조는 `test_every_exit_says_the_same`에서 일반 시험으로 실행한다.

```text
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[held by the drift watch]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[held and released since it arrived]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[another operating model]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[another pass criterion]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[another good label]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[no good label]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[another inspection region]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[something is hidden from the model now]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[judged with the same place hidden, by an earlier version]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[other model files]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a change of the model files on record]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[no model files kept]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[the evaluation no longer allows it]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[no basis kept]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[the hold cannot be read]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[the same picture rejected in another inspection]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[the inspection could not be read at the last comparison]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a reject nobody can link to its photo]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a person's pass, a reject nobody can link to its photo]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a person's pass given after that reject]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a person's pass given after that dispute]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a person's pass, then a line record of the same picture waits]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a person's pass, no identity of the picture, then rejected]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[a pass taken over by an earlier version]
backend/tests/test_one_verdict_at_every_exit.py::test_every_count_and_filter_says_the_same[the model's pass, a person's word on the same picture taken back]
backend/tests/test_one_verdict_at_every_exit.py::test_each_count_and_filter_follows_a_stop[summary_count]
backend/tests/test_one_verdict_at_every_exit.py::test_each_count_and_filter_follows_a_stop[day_count]
backend/tests/test_one_verdict_at_every_exit.py::test_each_count_and_filter_follows_a_stop[search_filter]
backend/tests/test_one_verdict_at_every_exit.py::test_each_count_and_filter_follows_a_stop[pass_filter]
backend/tests/test_one_verdict_at_every_exit.py::test_each_count_and_filter_follows_a_stop[to_confirm]
```

</details>

## 확인한 병합 경계

- `lost-lines.py`를 두 방향으로 돌렸다. 기준 쪽 18줄은 읽기 전용 설치 폴더를 위한 임시 예외 처리, 등록 폴더 검사와 판정 장부 잠금, 중단·대기 사본 수와 알림의 조건, 복원 명령 인수였다. 폴더는 쓸 때 만들고, 잠금·자기 폴더 검사·알림 불가 상태·사본 수·SHA256 인수는 각각 대응하는 코드에 남겼다.
- 기능 쪽 63줄 가운데 감시 폴더를 여는 코드는 등록부를 쓰는 기준 쪽에 넣었다. 새 사진 번호의 하한과 처음 본 사진의 보류는 복사·입고·중지 경로에서 확인한다. 중단 후 이어하기와 통보 대기 조건은 운영 현황에 남겼다. 화면의 안내 두 가지는 기존 `OperationalNotices`에 넣었다.
- 나머지 차이는 합의 뒤 호출을 위한 감싸기와 호출문, 설치 주석과 인증서 처리, 복원 명령의 인수 조합이다. 합의 부분은 담당자 몫으로 남기고 복원 명령은 사전 학습 가중치와 시계 확인, 해시를 모두 받는다.
- 첫 병합에서 `doubled-names.py`로 살핀 파이썬 파일 34개에서 이름 중복은 없었다. `gone-texts.py`에서 사라진 화면 문구는 0건이다. 첫 병합의 제외 표시는 리눅스, 서비스 관리자, GPU 명령 유무, 인증서 도구, 해당 기능이 있는 검토본에 한정한 조건이다.
- `203dae4c6`에서 감시 폴더 첫 확인과 일시 중지, `148687651`에서 복귀 때 공통 처리, `5e2f56bb5`에서 합의 대기 시험, `e3e7e9b27`에서 전송 번호, `440a31143`에서 승인 대기 표시, `fc736a015`에서 매회 폴더 확인을 반영했다.
- R96은 `1c276ef8c`, S161 a·b는 `9343cb500`·`b8f7cb1d2`, S349는 `9413a16c9`에 반영했다. R38은 기능 쪽에서 이미 고쳤다. R86·R87·R339는 각각 `d311ae093`·`f3b9d95e7`·`d1f7a35eb`에서 반영했다.
- 감시 중 보관한 파일을 다시 복원하는 경우는 `55f731dd5`, 교체 시점의 시각은 `076dd525b`, 처음 백업할 때의 폴더 생성과 바뀐 호출 규칙은 `02e05c6e9`에서 보완했다. 세 생성기는 개발 서버에서 실행했다.
- R87 시험은 목록에 올린 직후 쓰기 취소로 저널이 사라지게 한다. 복사본에서 확정한 행과 행 번호를 확인하고 저널이 따로 들어가지 않았는지 본다. `line-timing.sqlite`는 공통 트리의 실제 기록기로 쓰는 경우를 추가했다.
- 두 번째 병합에서 들어온 동시 쓰기 시험의 엄격한 예상 실패 11개는 온라인 백업으로 바꾼 뒤 해제했다. 이 변경으로 서비스를 멈추지 않고 백업하는 사용 절차가 생기지는 않는다.

## 중간 시험과 대조

- 개발 서버에서 처음 수집할 때 공통 트리에서 사라진 `second_item`을 불러오지 못했다. 사진을 열고 결정을 기록하는 현재 도우미로 바꿨다. 개발 서버에서 지원하지 않는 병렬 옵션을 뺀 뒤 한 프로세스로 실행했다.
- `mvr` 기능 원본 `2740714da`에서 주요 파일 8개는 186건 통과, 1건 건너뜀, 0건 실패였다. 백업 경로 시험도 2건 통과했다.
- `mvg pytest 52252429785`는 278건 통과, 11건 실패, 3건 예상 실패, 0건 건너뜀이었다. `mvr`에서 앱 정리 기능을 끄고 같은 11건이 실패했다. 모두 기준 트리에 없는 시험이다. 기준 트리에 컨테이너·비교 시험을 옮겨 대조하니 4건이 실패했다. 나머지는 기능 쪽의 도우미와 호출이 필요했다. 기준 트리에서 라인 사진 시험은 6건 통과했다.
- 컨테이너 첫 백업 폴더, 체크섬·오류 문구·서비스 경로, 수신처 재등록과 정정 대기, 판정 직전 본 정보와 사진 확인을 대조했다. `mvr` 재시도는 13건 통과, 3건 실패였다.
- `mvg pytest 52253680979`는 163건 통과, 8건 실패, 0건 건너뜀이었다. 기준 트리에서 통과한 라인 사진 6건은 합격 전제인 접수와 모델 평가가 빠져 새 보류 규칙에 걸렸다. 시험에서 이 전제를 갖추고 실제 중지 때 보관하는 경우를 추가했다. 새 라인 재검 시험과 추가 저장소 검사는 두 원본에서 그대로 실행할 수 없는 사례였다.
- `mvr` 진단 때 10건이 실패했다. 그중 6건은 임시 출력문 오타여서 제품 결과로 세지 않았다. 한 건을 다시 실행해 접수 미확인에 따른 보류를 확인했다. 이후 12건 중 11건 통과, 1건 실패였다. 라인 응답에 필요한 세 필드를 시험 자료에 추가한 뒤 `mvr`에서 그 1건도 통과했다.
- `mvg web 52255744391`은 타입 검사 뒤 새 관리 문구와 관리 요약의 서식 검사에서 멈췄다. 두 원본에는 이 변경이 없었다. 개발 서버의 저장소 서식 도구로 맞췄다.
- 새 공통 트리를 합치기 전 변경 파일에서 `count-marks.py`는 조건부 건너뜀 27곳, 시험 안의 호출 7곳, 예상 실패 표시 5곳을 찾았다. 매개변수 두 곳은 바깥 장식자와 안쪽 표시를 각각 센다. 실행 대상은 위의 3건이다.

## 전체 파일 단위 검증

- 제품과 공개 시험의 기준은 `23c786d54`다. 이어진 `2aab859ac`는 공개 실행에서 제외되는 시험의 대역만 고쳤다.
- 개발 서버 `mvr`에서 비공개 검토 파일 15개는 163건 통과, 1건 실패, 14건 예상 실패, 0건 건너뜀이었다. 실패한 디스크 부족 시험은 앱 정리 기능을 꺼도 같은 인수 오류가 났다. `92f6dacbc`는 1건 통과했고 `2740714da`에는 해당 시험이 없다. 복귀용 인수와 사본·백업 경로를 대역에서 확인하게 했다. 디스크가 찼을 때 현재 자료와 복귀 기록을 바꾸지 않는다는 검증은 그대로다.
- `mvr`에서 타입 검사·린트·빌드가 통과했다. 웹 단위 시험 325개 파일 2,945건 통과, 0건 건너뜀, 0건 실패였다. 빌드의 묶음 파일 크기 경고는 남았다. 데스크톱과 웹의 API 타입, 도우미 적용 범위의 세 생성기 모두 `--check`를 통과했다.

## 화면 확인

개발 서버의 별도 팀 서버에서 시험 프로젝트를 백업하고 복원했다. 복원된 라인 판정 1건에 보류 표시를 넣어 운영 화면과 재검 화면을 연결했다. 판정 자체를 저장하는 시험은 API에서 따로 했다. 두 번의 `mvr` 화면 확인은 각각 1건 통과했고, 두 번 모두 1366×768과 1920×1080에서 확인했다.

- 운영 현황에서 보류 1건을 펼치면 사진 이름, 판정 번호와 ‘다시 판정’이 한 줄에 보였다. 아래의 라인 재검도 1건이다. 링크를 누르면 같은 부품의 검토가 열렸다. 등록 사진과 학습 모델이 없다는 안내와 구별됐다.
- 라인 재검에서 사진이 없을 때의 안내, 부품 번호, 당시 합격과 보류 사유, 직접 확인 표시와 기록 칸이 보였다. 먼저 읽지 못하는 정책의 기록에서는 합격이 막혔다. 읽을 수 있는 기록에서 맡기 전후의 단추와 설명을 확인했다. 가로로 잘리거나 단추가 겹치지 않았다.
- 관리 요약의 저장 공간에 등록 때 쓰기 제한 없이 등록됐다는 안내가 보였다. 열 수가 달라져도 문구가 잘리지 않았다. 새 서버의 백업이 아직 없고 복원 날짜가 있는 상태였다.
- 판정 통보에서 주소 재등록 필요, 보관 1건, 다시 등록하거나 통보를 끝내는 방법을 확인했다. 768 높이에서는 아래쪽 조작을 보려면 스크롤한다. 외부로 보내지 않았다.

## 브라우저와 연동 시험

- `mvr` 가짜 서버는 32개 파일에서 436건 통과, 27건 건너뜀, 2건 실패였다. 복원 뒤 수신 주소 재등록과 통보 종료 시험은 통과했다. 두 실패는 운영 모델 파일 변경 안내가 한 번이어야 하는데 두 번 표시된 경우다. 첫 대조는 설명서 그림 폴더가 없어 시작 전 중단했고 전체 기준 트리 `92f6dacbc`로 대조하니 두 크기 모두 똑같이 실패했다. 기능 쪽에는 파일이 없다. 병행 작업 중인 모델 안내는 이 병합에서 바꾸지 않았다.
- `mvr` 팀 서버는 21개 파일에서 130건 통과, 1건 건너뜀, 5건 실패였다. 마지막 `team-start.spec.ts`에서 새 계정이나 역할을 첫 목록에서 찾지 못한 4건과 접근 변경이 409로 거절된 1건이다. 계정·역할 목록은 기본 100명씩 읽고, 변경 요청은 전체 명단과 비교한다. 이 파일만 새 서버에 올린 대조에서 `92f6dacbc`, `2740714da`, 병합본이 각각 8건 통과, 0건 건너뜀, 0건 실패였다. 앞선 파일의 계정 수를 따로 세지 않아 원인으로 단정할 수 없다. 두 원본에서 같은 21개 파일 전체를 다시 돌리지는 않았다.
- `mvr`에서 저장소의 고정 버전으로 연동 시험 환경을 만들고 `sh integrations/tests/server-test.sh`로 20개 파일을 실행했다. 710건 통과, 47건 건너뜀, 0건 실패, 경고 15건이었다.
- `mvr` 비공개 검토 파일 15개 재실행은 164건 통과, 14건 예상 실패, 0건 건너뜀, 0건 실패였다.

## 새 공통 트리와 합친 뒤

- `b60685c470`을 `e3e1d75b3`에서 합쳤다. 한계 문서에서 공통 트리 34~36번을 유지하고 복원 전에 시계를 맞추는 항목을 37번으로 두었다. 다른 곳에서 새 번호로 바꿔야 할 참조는 찾지 못했다.
- 세 도구는 전체 커밋 번호를 넣어 실행했다. 양쪽에서 사라진 줄은 각각 0줄, 변경한 파이썬 파일 46개에서 중복된 이름은 0개, 사라진 화면 문구는 0개였다.
- 복원과 설치에 추가한 표시는 프로젝트 설정에 쓰지 않는다. 새 공통 트리는 이미 `upgrade_changes`에 해당 설정을 반영했다. 새 모델 파일 `classifier.onnx`는 통째로 보관하는 모델 폴더 안에 있고 목록 시험에도 있다. 이전 트리에 없던 새 데이터베이스는 없었다. 백업에서 제외하는 승인 대기 표시는 유지했다. 사진 방향 기록은 통합 담당자가 병행 작업에서 합친다.

### 새 기준과 대조한 실패

- 앞서 `mvg pytest 52256828600`에서 공개 대상 534개 파일은 16,004건 통과, 17건 실패, 143건 예상 실패, 64건 건너뜀이었다. `mvg pytest 52271770775`에서 설치·라인 응답·검사 세 파일을 한 프로세스로 다시 돌려 88건 통과, 4건 실패, 7건 예상 실패, 0건 건너뜀을 확인했다.
- 실패한 시험 중 같은 이름이 있던 것을 `mvr`에서 대조했다. `92f6dacbc`는 14건 통과, 2건 실패였다. 분류 시험의 사진 이름표 누락과 라인 응답 시한 시험의 엄격한 예상 실패가 뜻밖에 통과한 경우다. `2740714da`에 있던 4건은 모두 통과했다. 나머지 사례는 해당 원본에 없다.
- `e3e1d75b3`에서 기존 기준의 두 실패는 해소됐다. 설정 키와 저장소 목록 검사를 포함한 `mvg pytest 52279291918`에서 106건 통과, 15건 실패, 1건 예상 실패, 2건 건너뜀이었다. `mvr`에서 앱 정리 기능을 끄고 위의 실패를 다시 확인했다. 10건 통과, 같은 15건 실패, 1건 예상 실패, 2건 건너뜀이었다.
- `4af136ebe`에서 이전 감시 기록의 일시 정지 표를 만들고 새 파일이 들어와야만 복원 순번을 읽게 했다. 기존 일시 정지 기록은 유지한다.
- `cd8c5ec4c`에서 원본을 응용 프로그램이 바꿀 수 없도록 쿼리 전용으로 두되 SQLite가 마지막 연결을 닫을 때 빈 임시 저널을 정리할 수 있게 했다. 디스크가 차서 복사에 실패해도 이번 백업이 만든 임시 사본의 저널만 정리한다.
- `5668e0fb5`에서 설치기의 서비스 응답 확인에 맞춰 시험 대역이 한 번 접속을 받고 끝나게 했다. 쓰기 가능 경로를 포함한 서비스 단위 항목을 새 설치본과 정확히 대조한다.
- `f5cf8bc55`에서 한 행만 읽지 못했을 때의 건수·재검 안내와 저장소 전체를 읽지 못했을 때의 안내를 구분해 검사한다.
- `7eaf4326c`에서 백업이 합격 사진을 뺄지 결정하는 경로를 판정 대조표에 넣고, 같은 판정이라도 중지 중에는 보관하는지 확인했다. 기존 사진 시험 두 곳에도 접수와 평가가 유효한 합격을 넣었다.
- 디스크 부족 이외의 해당 사례를 다시 확인한 `mvg pytest 52284530934`에서 18건 통과, 1건 예상 실패, 0건 실패, 0건 건너뜀이었다. 디스크 부족 사례는 아래 마지막 실행에 포함했다.
- 앞서 `mvr`의 실제 백엔드 브라우저 시험은 43개 파일 366건 통과, 1건 건너뜀, 0건 실패였다. 게시자 원본 파일을 올리는 승인 시험은 건너뛰었다.

## 새 공통 트리에서 첫 수정 후 `7eaf4326c`

- 개발 서버 `mvr`에서 타입 검사, 린트, 웹 전체 단위 시험 331개 파일 2,986건과 빌드가 통과했다. 실패와 건너뜀은 0건이다. 빌드 묶음 크기 경고는 남았다. 새 공통 트리에서 세 생성기를 다시 실행하고 세 결과를 가져왔다. 바뀐 내용은 없었다. 마지막 수정 뒤 `--check` 3건이 모두 통과했다.
- `mvr`에서 다음 세 시험은 이름을 지정해 확인했다. 모두 통과했고 건너뜀과 실패는 없었다. 사용자 서비스 관리자에서 실제 임시 단위를 시작한 첫 사례도 포함한다.
  - `backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else`
  - `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`
  - `backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[backup-full]`
- 기존 15개 검토 파일에 새 트리에서 공개 실행 제외 목록과 일치하는 나머지 5개까지 더해 `mvr`에서 20개 전체를 실행했다. 190건 통과, 16건 예상 실패, 실패와 건너뜀은 0건이다.
- 이 코드에서도 `mvr` 팀 서버의 복원 화면 확인 1건이 통과했다. 같은 네 화면을 두 크기로 다시 확인했다. 보류 1건의 ‘다시 판정’으로 재검에 들어가 ‘맡고 확인 시작’을 눌렀다. 부품 확인 안내, 확인 내용 입력란과 합격·불합격 단추가 잘리지 않았다. 화면에서 판정 단추는 누르지 않았다.
- `mvr` 가짜 서버 32개 파일은 438건 통과, 27건 건너뜀, 0건 실패였다. 새 공통 트리가 고친 모델 안내 중복 두 건도 두 크기 모두 통과했다.
- `mvr` 팀 서버 20개 파일은 127건 통과, 1건 건너뜀, 0건 실패였다. 마지막 계정·역할 파일 `team-start.spec.ts`는 새 서버에서 8건 통과, 0건 건너뜀, 0건 실패였다. 합계 135건 통과, 1건 건너뜀이다. 21개를 한꺼번에 실행할 때의 문제는 따로 고치지 않았다.
- `mvr` 실제 백엔드 43개 파일은 368건 통과, 1건 건너뜀, 0건 실패였다. 기존 `web/e2e-http/watch-markers.spec.ts:339`는 지금 343행의 ‘완료 표시 대기와 판정 대기를 구분하고 일시 정지 중 들어온 파일은 재개 후 확인한다’로, 앞선 실행과 이 실행에서 모두 통과했다.
- `mvg pytest 52285143787`에서 관련 545개 파일은 16,253건 통과, 1건 실패, 147건 예상 실패, 68건 건너뜀, 수집 오류 0건이었다. 실패한 파일 하나만 같은 코드로 한 프로세스에서 실행한 `mvg pytest 52300954674`는 40건 통과, 실패·건너뜀·예상 실패 0건이었다.

## 여러 저장소에 한 번에 쓸 때 남는 저널

검사 기록과 판정 장부에 한꺼번에 쓰면 SQLite는 개별 저장소의 `-journal` 외에 `run.sqlite-mj8D72C29FB` 같은 임시 파일도 쓴다. 백업에서 파일 목록을 만든 뒤 이 파일이 사라지면 검사 자료를 잃은 것처럼 처리해 백업을 멈췄다. 위의 실패 한 건에서 이 경로를 확인했다.

- 부하에 기대지 않고 목록을 읽은 직후 같은 형식의 파일을 지웠다. `mvr`에서 앱 정리 기능을 끄고 임시 시험 `backend/tests/test_super_journal_case.py::test_the_journal_of_attached_stores_disappears_at_the_copy`를 실행했다. `92f6dacbc`와 `7eaf4326c`에서는 세 번 시도한 뒤 실패했고 `2740714da`에서는 파일을 찾지 못했다. 각 실행은 실패 1건, 통과·건너뜀 0건이다. 새 공통 트리와 처음 기준의 `team_restore.py`와 `team_contents.py`는 같다.
- `42da0a0a7`에서 같은 폴더의 본체를 SQLite로 복사한 경우에만 그 본체에 해당하는 임시 저널 이름을 건너뛴다. 이름이 비슷한 일반 파일은 그대로 보관한다. 압축 파일 안의 데이터베이스에서 확정된 행을 읽고 일반 파일의 내용도 대조했다.
- 위의 재현 시험을 `backend/tests/test_backup_while_writing_2026_12_24.py`에 넣었다. 일반 저널을 쓰기 취소로 없애는 경우까지 두 건을 지정해 `mvr`에서 앱 정리 기능을 끄고 실행했다. 2건 통과, 실패와 건너뜀은 0건이다.

## 인계 시점

- 마지막 커밋에서 공개 실행 제외 목록과 일치하는 20개 파일의 결과는 `mvr` 190건 통과, 16건 예상 실패, 실패와 건너뜀은 0건이다. 이 시험은 모두 개발 서버에서 실행했다.
- 통합 담당자의 요청으로 `mvg pytest 52302747403`의 결과를 기다리는 로컬 프로세스만 종료했다. 공개 실행은 계속된다. 별도 추가 재실행은 하지 않았다.
- 백엔드 전체 시험과 `installed-service.yml`의 새 운영체제 설치는 실행하지 않았다. 이번 병합에서 실제 GPU 설치나 공유 폴더의 재마운트도 시험하지 않았다. GPU 설치 시험은 명령 대역을 썼다.
- 화면 확인에 사용한 임시 서버 세 개는 각각 종료했다. 마지막 시험 뒤 개발 서버의 작업 폴더와 임시 폴더에 남은 프로세스가 없었고 시험 포트에서 대기하는 서비스도 없었다. `mvr --drop`으로 개발 서버의 작업 사본과 임시 폴더를 정리했다. 화면 파일은 저장소에 넣지 않았다.

## 실행 중 실패한 사례

<details>
<summary>mvr 첫 수집 (1건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py
```

</details>

<details>
<summary>mvg 52252429785 (11건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py::test_a_re_check_of_the_backup_that_reads_as_a_pass_is_held[the re-check waits]
backend/tests/test_restored_passes_2026_12_24.py::test_a_re_check_of_the_backup_that_reads_as_a_pass_is_held[the re-check arrived]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[never sent]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[sent without an answer]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_and_reads_as_another_class_waits_for_a_person
backend/tests/test_restore_followup.py::test_a_weight_folder_inside_the_data_folder_needs_no_answer
backend/tests/test_data_folder_links.py::test_backup_refuses_an_archive_path_that_leaves_the_data_folder[backups/scheduled-.]
backend/tests/test_data_folder_links.py::test_backup_refuses_an_archive_path_that_leaves_the_data_folder[backups/scheduled/a.tar.gz-new]
backend/tests/test_container_backup.py::test_the_documented_commands_back_up_and_restore_a_volume
backend/tests/test_container_backup.py::test_a_volume_that_holds_anything_is_refused_and_a_failed_restore_can_be_repeated
backend/tests/test_compare_readings.py::test_one_record_that_is_no_text_does_not_stop_the_comparison
```

</details>

<details>
<summary>mvr 앱 정리 제외 (11건)</summary>

```text
backend/tests/test_container_backup.py::test_a_volume_that_holds_anything_is_refused_and_a_failed_restore_can_be_repeated
backend/tests/test_container_backup.py::test_the_documented_commands_back_up_and_restore_a_volume
backend/tests/test_restore_followup.py::test_a_weight_folder_inside_the_data_folder_needs_no_answer
backend/tests/test_data_folder_links.py::test_backup_refuses_an_archive_path_that_leaves_the_data_folder[backups/scheduled/a.tar.gz-new]
backend/tests/test_data_folder_links.py::test_backup_refuses_an_archive_path_that_leaves_the_data_folder[backups/scheduled-.]
backend/tests/test_compare_readings.py::test_one_record_that_is_no_text_does_not_stop_the_comparison
backend/tests/test_restored_passes_2026_12_24.py::test_a_re_check_of_the_backup_that_reads_as_a_pass_is_held[the re-check waits]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[never sent]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[sent without an answer]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_and_reads_as_another_class_waits_for_a_person
backend/tests/test_restored_passes_2026_12_24.py::test_a_re_check_of_the_backup_that_reads_as_a_pass_is_held[the re-check arrived]
```

</details>

<details>
<summary>mvr 기준 트리 대조 (4건)</summary>

```text
backend/tests/test_container_backup.py::test_the_document_backs_up_with_the_product_and_never_with_plain_tar
backend/tests/test_container_backup.py::test_the_documented_commands_back_up_and_restore_a_volume
backend/tests/test_container_backup.py::test_a_volume_that_holds_anything_is_refused_and_a_failed_restore_can_be_repeated
backend/tests/test_compare_readings.py::test_one_record_that_is_no_text_does_not_stop_the_comparison
```

</details>

<details>
<summary>mvr 첫 수정 뒤 (3건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[sent without an answer]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[never sent]
backend/tests/test_restored_passes_2026_12_24.py::test_a_line_pass_waiting_after_restore_is_listed_and_can_be_rejected
```

</details>

<details>
<summary>mvg 52253680979 (8건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py::test_a_line_pass_waiting_after_restore_is_listed_and_can_be_rejected
backend/tests/test_line_originals_ledger.py::test_an_automatic_pass_with_a_sample_nobody_can_read_keeps_its_photo_and_goes_into_the_backup
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[modelFingerprint-index]
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[modelFingerprint-index lost]
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[designationRevision-index]
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[designationRevision-index lost]
backend/tests/test_line_originals_ledger.py::test_a_backup_follows_the_decision_and_names_what_is_missing
backend/tests/test_backup_while_writing_2026_12_24.py::test_every_store_of_the_run_and_every_secret_store_has_a_case
```

</details>

<details>
<summary>mvr 임시 진단 (10건)</summary>

```text
backend/tests/test_backup_while_writing_2026_12_24.py::test_every_store_of_the_run_and_every_secret_store_has_a_case
backend/tests/test_line_originals_ledger.py::test_an_automatic_pass_with_a_sample_nobody_can_read_keeps_its_photo_and_goes_into_the_backup
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[modelFingerprint-index]
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[designationRevision-index]
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[modelFingerprint-index lost]
backend/tests/test_line_originals_ledger.py::test_a_backup_follows_the_decision_and_names_what_is_missing
backend/tests/test_line_originals_ledger.py::test_a_pass_that_does_not_name_its_model_files_keeps_its_photo_and_is_no_decided_photo[designationRevision-index lost]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[never sent]
backend/tests/test_restored_passes_2026_12_24.py::test_a_sorting_result_that_waited_leaves_as_itself_and_never_above_the_original[sent without an answer]
backend/tests/test_restored_passes_2026_12_24.py::test_a_line_pass_waiting_after_restore_is_listed_and_can_be_rejected
```

</details>

<details>
<summary>mvr 접수 조건 확인 (1건)</summary>

```text
backend/tests/test_line_originals_ledger.py::test_an_automatic_pass_with_a_sample_nobody_can_read_keeps_its_photo_and_goes_into_the_backup
```

</details>

<details>
<summary>mvr 재검 응답 확인 (1건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py::test_a_line_pass_waiting_after_restore_is_listed_and_can_be_rejected
```

</details>

<details>
<summary>mvr 비공개 검토 파일 (1건)</summary>

```text
backend/tests/test_crosscheck_deletion_2026_12_24.py::test_fill_failure_is_confined_to_unpublished_copy
```

</details>

<details>
<summary>mvr 복귀 시험에서 앱 정리 제외 (1건)</summary>

```text
backend/tests/test_crosscheck_deletion_2026_12_24.py::test_fill_failure_is_confined_to_unpublished_copy
```

</details>

<details>
<summary>mvg 52256828600 (17건)</summary>

```text
backend/tests/test_restored_passes_2026_12_24.py::test_a_watch_of_a_project_that_was_never_restored_does_not_ask_for_the_first_look
backend/tests/test_inspection_runs.py::test_classification_mode_matches_the_inspection_with_renamed_and_recorded_normal_labels
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py::test_pass_outside_pass_folder
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_a_ledger_that_cannot_be_read_is_named_once_with_its_folder[one record]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[state]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[description]
backend/tests/test_line_originals.py::test_passes_are_not_in_the_backup_and_the_restored_record_says_so
backend/tests/test_upgrade_settings_2026_12_22.py::test_a_return_on_a_data_folder_that_is_a_mount_point
backend/tests/test_crosscheck_perf_round2_2026_12_22.py::test_legacy_upgrade_interruption_and_designation_boundary
backend/tests/test_server_care_2026_12_22.py::test_the_drill_restores_the_newest_backup_compares_it_and_leaves_the_live_folder_alone
backend/tests/test_server_care_2026_12_22.py::test_the_readiness_page_shows_the_installation_and_changes_nothing
backend/tests/test_server_care_2026_12_22.py::test_the_unit_of_the_web_server_grants_what_it_granted_before
backend/tests/test_crosscheck_linehard_2026_12_22.py::test_deadline_before_headers[first]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[yes-0]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[no-3]
backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[backup-full]
backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row
```

</details>

<details>
<summary>mvg 52271770775 (4건)</summary>

```text
backend/tests/test_crosscheck_linehard_2026_12_22.py::test_deadline_before_headers[first]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[yes-0]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[no-3]
backend/tests/test_inspection_runs.py::test_classification_mode_matches_the_inspection_with_renamed_and_recorded_normal_labels
```

</details>

<details>
<summary>mvr 기존 기준 (2건)</summary>

```text
backend/tests/test_inspection_runs.py::test_classification_mode_matches_the_inspection_with_renamed_and_recorded_normal_labels
backend/tests/test_crosscheck_linehard_2026_12_22.py::test_deadline_before_headers[first]
```

</details>

<details>
<summary>mvg 52279291918 (15건)</summary>

```text
backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[backup-full]
backend/tests/test_upgrade_settings_2026_12_22.py::test_a_return_on_a_data_folder_that_is_a_mount_point
backend/tests/test_crosscheck_perf_round2_2026_12_22.py::test_legacy_upgrade_interruption_and_designation_boundary
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_a_ledger_that_cannot_be_read_is_named_once_with_its_folder[one record]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[state]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[description]
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py::test_pass_outside_pass_folder
backend/tests/test_line_originals.py::test_passes_are_not_in_the_backup_and_the_restored_record_says_so
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[yes-0]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[no-3]
backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row
backend/tests/test_server_care_2026_12_22.py::test_the_drill_restores_the_newest_backup_compares_it_and_leaves_the_live_folder_alone
backend/tests/test_server_care_2026_12_22.py::test_the_readiness_page_shows_the_installation_and_changes_nothing
backend/tests/test_server_care_2026_12_22.py::test_the_unit_of_the_web_server_grants_what_it_granted_before
backend/tests/test_restored_passes_2026_12_24.py::test_a_watch_of_a_project_that_was_never_restored_does_not_ask_for_the_first_look
```

</details>

<details>
<summary>mvr 새 기준에서 앱 정리 제외 (15건)</summary>

```text
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_a_ledger_that_cannot_be_read_is_named_once_with_its_folder[one record]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[description]
backend/tests/test_upgrade_precheck_unread_2026_12_24.py::test_settings_that_cannot_be_read_do_not_end_the_check[state]
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py::test_pass_outside_pass_folder
backend/tests/test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[yes-0]
backend/tests/test_backup_restore_review_2026_12_22.py::test_the_installer_ends_with_its_own_status_when_a_reboot_leaves_the_service_down[no-3]
backend/tests/test_server_care_2026_12_22.py::test_the_readiness_page_shows_the_installation_and_changes_nothing
backend/tests/test_server_care_2026_12_22.py::test_the_unit_of_the_web_server_grants_what_it_granted_before
backend/tests/test_server_care_2026_12_22.py::test_the_drill_restores_the_newest_backup_compares_it_and_leaves_the_live_folder_alone
backend/tests/test_upgrade_settings_2026_12_22.py::test_a_return_on_a_data_folder_that_is_a_mount_point
backend/tests/test_crosscheck_perf_round2_2026_12_22.py::test_legacy_upgrade_interruption_and_designation_boundary
backend/tests/test_restored_passes_2026_12_24.py::test_a_watch_of_a_project_that_was_never_restored_does_not_ask_for_the_first_look
backend/tests/test_acceptance_disk_faults.py::test_a_write_that_fails_part_way_keeps_every_record_true[backup-full]
backend/tests/test_line_originals.py::test_passes_are_not_in_the_backup_and_the_restored_record_says_so
```

</details>

<details>
<summary>mvg 52285143787 (1건)</summary>

```text
backend/tests/test_review_verdict_fixes_2026_12_18.py::test_a_reject_made_while_a_backup_runs_still_holds_after_the_restore[copy]
```

</details>

`mvr` 가짜 서버와 기준 트리에서 각각 같은 2건이 실패했다.

- `web/e2e/stopped-inspection.spec.ts:24:5 › 1366x768 › 파일이 바뀐 운영 모델은 어느 화면에서도 운영 중이 아니고, 다시 지정하면 돌아온다`
- `web/e2e/stopped-inspection.spec.ts:24:5 › 1920x1080 › 파일이 바뀐 운영 모델은 어느 화면에서도 운영 중이 아니고, 다시 지정하면 돌아온다`

`mvr` 팀 서버에서 21개 파일을 함께 실행했을 때 실패한 5건이다.

- `web/e2e-team/team-start.spec.ts:34:1 › 사용자를 추가하면서 프로젝트 역할을 정하고, 그 검사자는 새 검사 묶음 없이 시작한다`
- `web/e2e-team/team-start.spec.ts:371:1 › 이전 명단에서 보낸 기본 역할과 개별 역할 변경을 거절하고 최신 권한을 다시 읽는다`
- `web/e2e-team/team-start.spec.ts:423:1 › 소유권 이전 대화상자를 연 뒤 권한이 바뀌면 이전을 중단하고 새 명단에서 다시 확인한다`
- `web/e2e-team/team-start.spec.ts:455:1 › 개별 역할이 있는 프로젝트 소유자의 권한을 표시하고 관리자 확인 후에만 담당자로 되돌린다`
- `web/e2e-team/team-start.spec.ts:490:1 › 지정한 사람만 보던 프로젝트를 팀에 열기 전에 새로 접근할 역할을 낮춘다`

## 실행 범위

바꾼 함수와 저장 키, 사유 코드, 경로와 화면 문구를 쓰는 곳을 찾고 설치 및 복원 시험, 대상 화면의 브라우저 파일을 더했다. 실행 목록은 파일 단위로 골랐다. 웹 단위 시험은 전체를 대상으로 했다. 백엔드 전체와 실제 설치 환경 점검은 통합 단계에 남긴다.

<details>
<summary>새 기준으로 바뀌며 추가된 백엔드 파일 (11건)</summary>

```text
backend/tests/test_crosscheck_explain_round2_2026_12_22.py
backend/tests/test_crosscheck_explain_round3_2026_12_22.py
backend/tests/test_evaluation_files_2026_12_25.py
backend/tests/test_explanation_access_2026_12_22.py
backend/tests/test_later_results_2026_12_25.py
backend/tests/test_map_content_2026_12_23.py
backend/tests/test_one_record_stops_no_map_2026_12_23.py
backend/tests/test_recheck_reasons_2026_12_23.py
backend/tests/test_review_claude_explain_2026_12_22.py
backend/tests/test_upright_everywhere_2026_12_22.py
backend/tests/test_weak_model_no_pass_2026_12_25.py
```

</details>

<details>
<summary>mvg pytest 52285143787과 진행 중인 52302747403의 파일 (545건)</summary>

```text
backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py
backend/tests/test_a_project_is_repaired_before_its_first_request_2026_12_26.py
backend/tests/test_acceleration.py
backend/tests/test_acceptance_admission.py
backend/tests/test_acceptance_backup.py
backend/tests/test_acceptance_body_admission.py
backend/tests/test_acceptance_clock.py
backend/tests/test_acceptance_disk_faults.py
backend/tests/test_acceptance_gpu_loss.py
backend/tests/test_acceptance_inspection_ids.py
backend/tests/test_acceptance_kill_backup.py
backend/tests/test_acceptance_kill_exclude.py
backend/tests/test_acceptance_kill_import.py
backend/tests/test_acceptance_kill_label.py
backend/tests/test_acceptance_kill_operation.py
backend/tests/test_acceptance_kill_restore.py
backend/tests/test_acceptance_kill_training.py
backend/tests/test_acceptance_model_import.py
backend/tests/test_acceptance_object_ids.py
backend/tests/test_acceptance_outbound.py
backend/tests/test_acceptance_rollback_2026_12_22.py
backend/tests/test_acceptance_service_sandbox.py
backend/tests/test_acceptance_service_unit.py
backend/tests/test_acceptance_worker_exit.py
backend/tests/test_access_review.py
backend/tests/test_admin_folder_labels.py
backend/tests/test_alert_mail.py
backend/tests/test_allowed_folders.py
backend/tests/test_annotation_batch_integrity.py
backend/tests/test_annotation_load_failure.py
backend/tests/test_annotation_merge_class_identity.py
backend/tests/test_annotation_mixed_vector_mask.py
backend/tests/test_annotation_path_security.py
backend/tests/test_annotation_recovery.py
backend/tests/test_annotation_save_transactions.py
backend/tests/test_annotation_source_encoding.py
backend/tests/test_annotation_training_overlay.py
backend/tests/test_anomaly_offline_reconstruction.py
backend/tests/test_answer_of_the_model_2026_12_25.py
backend/tests/test_api_v2.py
backend/tests/test_api_v2_audit_contract.py
backend/tests/test_api_v2_lifecycle.py
backend/tests/test_api_v2_patchcore.py
backend/tests/test_api_v2_photo_duplicates.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_api_v2_reports.py
backend/tests/test_api_v2_segmentation.py
backend/tests/test_api_v2_upload_controls.py
backend/tests/test_archive_import_worker.py
backend/tests/test_archive_nested_scopes.py
backend/tests/test_assistant_approval_delivery.py
backend/tests/test_assistant_collection_pages.py
backend/tests/test_assistant_commit.py
backend/tests/test_assistant_decision_preview.py
backend/tests/test_assistant_destination.py
backend/tests/test_assistant_live_replay.py
backend/tests/test_assistant_local_provider.py
backend/tests/test_assistant_operation_preview.py
backend/tests/test_assistant_product_journeys.py
backend/tests/test_assistant_project_removal.py
backend/tests/test_assistant_trends.py
backend/tests/test_assistant_write_values.py
backend/tests/test_audit_class_overrides.py
backend/tests/test_automated_trials.py
backend/tests/test_automation_catalog.py
backend/tests/test_backup_holds_what_it_lists_2026_12_25.py
backend/tests/test_backup_lock_wait_2026_12_19.py
backend/tests/test_backup_proof_2026_12_24.py
backend/tests/test_backup_restore_review_2026_12_22.py
backend/tests/test_backup_retry_message.py
backend/tests/test_backup_secrets_by_hand_2026_12_22.py
backend/tests/test_backup_while_writing_2026_12_24.py
backend/tests/test_beginner_errors_korean.py
backend/tests/test_calibration_evidence.py
backend/tests/test_camera_preview_upgrade.py
backend/tests/test_candidate_before_its_answer.py
backend/tests/test_carried_decisions.py
backend/tests/test_check_and_publication_2026_12_23.py
backend/tests/test_class_rename.py
backend/tests/test_class_semantics.py
backend/tests/test_compare_readings.py
backend/tests/test_comparison_compute_target.py
backend/tests/test_comparison_durable_jobs.py
backend/tests/test_compute_capacity.py
backend/tests/test_container_backup.py
backend/tests/test_copy_folder_mark_2026_12_24.py
backend/tests/test_copy_folders_follow_2026_12_23.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_notices_are_told_2026_12_25.py
backend/tests/test_copy_receipts_2026_12_22.py
backend/tests/test_copy_retention_2026_12_22.py
backend/tests/test_count_of_both_sides_2026_12_25.py
backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py
backend/tests/test_crosscheck_allowed_folders_2026_12_20.py
backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py
backend/tests/test_crosscheck_allowed_folders_round3_2026_12_22.py
backend/tests/test_crosscheck_astra_fix_2026_12_20.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_drift_2026_12_20.py
backend/tests/test_crosscheck_evalsheet_2026_12_22.py
backend/tests/test_crosscheck_existing_linehard_2026_12_22.py
backend/tests/test_crosscheck_existing_verdict_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_crosscheck_explain_2026_12_20.py
backend/tests/test_crosscheck_explain_round2_2026_12_22.py
backend/tests/test_crosscheck_explain_round3_2026_12_22.py
backend/tests/test_crosscheck_fixes.py
backend/tests/test_crosscheck_followup_2026_12_19.py
backend/tests/test_crosscheck_guard_2026_12_22.py
backend/tests/test_crosscheck_held_2026_12_28.py
backend/tests/test_crosscheck_join_2026_12_23.py
backend/tests/test_crosscheck_join_3c_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_5_2026_12_24.py
backend/tests/test_crosscheck_join_recheck_6_2026_12_24.py
backend/tests/test_crosscheck_labelask_2026_12_22.py
backend/tests/test_crosscheck_line_round_2026_12_23.py
backend/tests/test_crosscheck_line_server_2026_12_22.py
backend/tests/test_crosscheck_linehard_2026_12_22.py
backend/tests/test_crosscheck_lineorig_2026_12_22.py
backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py
backend/tests/test_crosscheck_linetime_2026_12_22.py
backend/tests/test_crosscheck_linetime_round2_2026_12_22.py
backend/tests/test_crosscheck_mutation_2026_12_17.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_crosscheck_perf_2026_12_20.py
backend/tests/test_crosscheck_perf_round2_2026_12_22.py
backend/tests/test_crosscheck_perf_round3_2026_12_22.py
backend/tests/test_crosscheck_perf_round4_2026_12_23.py
backend/tests/test_crosscheck_perf_round5_2026_12_23.py
backend/tests/test_crosscheck_regionalign_2026_12_22.py
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_review_guard_2026_12_20.py
backend/tests/test_crosscheck_security_2026_12_17.py
backend/tests/test_crosscheck_verdict.py
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_crosscheck_verdict_second_2026_12_19.py
backend/tests/test_damaged_history_loses_no_reject_2026_12_26.py
backend/tests/test_damaged_results_pages_2026_12_25.py
backend/tests/test_data_folder_links.py
backend/tests/test_data_workbench_readonly_storage.py
backend/tests/test_dataset_import_contract.py
backend/tests/test_dataset_metadata_api.py
backend/tests/test_dataset_versions.py
backend/tests/test_day_one_calibration.py
backend/tests/test_day_one_routing.py
backend/tests/test_decision_store_creation.py
backend/tests/test_deleted_reject_2026_12_23.py
backend/tests/test_dense_training_receipts.py
backend/tests/test_device.py
backend/tests/test_dino_anomaly_export.py
backend/tests/test_doubted_values_2026_12_26.py
backend/tests/test_draft_adoption_stats.py
backend/tests/test_draft_adoption_undo.py
backend/tests/test_drift_hold_paths.py
backend/tests/test_drift_watch.py
backend/tests/test_e08_backup_recovery.py
backend/tests/test_e08_import_recovery.py
backend/tests/test_e08_restore_recovery.py
backend/tests/test_earlier_forms_2026_12_24.py
backend/tests/test_earlier_good_name_by_a_photo_2026_12_26.py
backend/tests/test_earlier_name_of_the_good_label_2026_12_26.py
backend/tests/test_earlier_records_2026_12_24.py
backend/tests/test_edge_candidate_2026_12_27.py
backend/tests/test_edge_labels_2026_12_27.py
backend/tests/test_edge_rules_2026_12_27.py
backend/tests/test_embedded_label_quality.py
backend/tests/test_embedded_oss_packaging.py
backend/tests/test_embedded_search_strategy.py
backend/tests/test_ended_basis_compares_at_once_2026_12_25.py
backend/tests/test_ended_copies_leave_first_2026_12_25.py
backend/tests/test_ended_name_of_the_good_label_2026_12_26.py
backend/tests/test_evaluation_by_the_frozen_photos_2026_12_25.py
backend/tests/test_evaluation_files_2026_12_25.py
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py
backend/tests/test_evaluation_recovery.py
backend/tests/test_evaluation_sheet_basis.py
backend/tests/test_evaluation_sheets.py
backend/tests/test_evaluation_source_overlay.py
backend/tests/test_evaluation_training_provenance.py
backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py
backend/tests/test_every_shared_reason_ends_in_a_round_2026_12_25.py
backend/tests/test_evidence_outlook.py
backend/tests/test_explanation_access_2026_12_22.py
backend/tests/test_export_calibration_integrity.py
backend/tests/test_exported_inference_verdict.py
backend/tests/test_extension_dino_finetune.py
backend/tests/test_extension_resume_state.py
backend/tests/test_extension_search_reuse.py
backend/tests/test_factory_webhook.py
backend/tests/test_field_evidence.py
backend/tests/test_field_export_layouts.py
backend/tests/test_field_learning_stops.py
backend/tests/test_field_photos_mark_a_whole_search_2026_12_25.py
backend/tests/test_field_tally_2026_12_24.py
backend/tests/test_files_leave_as_one_moment_2026_12_25.py
backend/tests/test_first_opinion_join_2026_12_24.py
backend/tests/test_first_opinion_reader_2026_12_23.py
backend/tests/test_first_opinion_unseen_2026_12_22.py
backend/tests/test_fixture_flow_integration.py
backend/tests/test_flow_class_save_validation.py
backend/tests/test_flow_comparison_integrity.py
backend/tests/test_flow_debug_cache.py
backend/tests/test_flow_export_release.py
backend/tests/test_flow_package.py
backend/tests/test_flow_review_guardrails.py
backend/tests/test_flow_workspace_upgrade.py
backend/tests/test_flowchart_drafts.py
backend/tests/test_flowchart_editable_graph.py
backend/tests/test_flowchart_engine.py
backend/tests/test_flowchart_execution_target.py
backend/tests/test_flowchart_flow_contract.py
backend/tests/test_flowchart_model_verification.py
backend/tests/test_flowchart_partial_cancel.py
backend/tests/test_folder_grants_upgrade_2026_12_22.py
backend/tests/test_foundation_labeling_api.py
backend/tests/test_generated_recipe_multiclass_export.py
backend/tests/test_geometry_flow_completion.py
backend/tests/test_getitune_cuda.py
backend/tests/test_good_label_readers_2026_12_24.py
backend/tests/test_good_label_unread_2026_12_25.py
backend/tests/test_good_label_waiting_2026_12_24.py
backend/tests/test_gpu_pool.py
backend/tests/test_held_files_2026_12_27.py
backend/tests/test_held_out_replay_fallback.py
backend/tests/test_history_belongs_together_2026_12_26.py
backend/tests/test_history_entries_2026_12_24.py
backend/tests/test_history_entries_line_2026_12_24.py
backend/tests/test_hold_reasons_across_paths.py
backend/tests/test_home_retrain.py
backend/tests/test_index_fill_2026_12_27.py
backend/tests/test_industrial_adapters.py
backend/tests/test_input_preparation.py
backend/tests/test_inspection_carry.py
backend/tests/test_inspection_device.py
backend/tests/test_inspection_execution_choice.py
backend/tests/test_inspection_history.py
backend/tests/test_inspection_ledger_contention.py
backend/tests/test_inspection_region.py
backend/tests/test_inspection_runs.py
backend/tests/test_inspection_shutdown_2026_12_26.py
backend/tests/test_inspection_throughput_equivalence.py
backend/tests/test_inspection_waits_for_its_file_2026_12_25.py
backend/tests/test_install_guards.py
backend/tests/test_installer_first_day.py
backend/tests/test_intake_lineage.py
backend/tests/test_interrupted_copies_2026_12_23.py
backend/tests/test_isolated_worker_imports.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_join_copy_folders_2026_12_23.py
backend/tests/test_join_fixes_2026_12_23.py
backend/tests/test_join_labels_2026_12_26.py
backend/tests/test_join_repaired_copies_2026_12_24.py
backend/tests/test_kept_line_photos.py
backend/tests/test_label_format_audit_2026_12_19.py
backend/tests/test_label_names_2026_12_25.py
backend/tests/test_label_quality.py
backend/tests/test_label_quality_immutable_basis.py
backend/tests/test_label_requests.py
backend/tests/test_label_suggestions.py
backend/tests/test_labeling_loop_composition.py
backend/tests/test_labeling_workflow_features.py
backend/tests/test_last_question_before_a_copy_2026_12_25.py
backend/tests/test_later_results_2026_12_25.py
backend/tests/test_ledger_follows_2026_12_23.py
backend/tests/test_ledger_without_records_2026_12_25.py
backend/tests/test_legacy_decision_projection.py
backend/tests/test_legacy_model_inputs.py
backend/tests/test_line_answers_2026_12_22.py
backend/tests/test_line_capture_2026_12_22.py
backend/tests/test_line_capture_evidence.py
backend/tests/test_line_commissioning.py
backend/tests/test_line_confirmation_join_2026_12_24.py
backend/tests/test_line_dispute_2026_12_24.py
backend/tests/test_line_first_reject_2026_12_22.py
backend/tests/test_line_inference.py
backend/tests/test_line_join_2026_12_23.py
backend/tests/test_line_key_review.py
backend/tests/test_line_originals.py
backend/tests/test_line_originals_ledger.py
backend/tests/test_line_pass_not_released_2026_12_22.py
backend/tests/test_line_pass_stop_2026_12_22.py
backend/tests/test_line_photo_needs_a_look_2026_12_25.py
backend/tests/test_line_photo_parts.py
backend/tests/test_line_photos_and_first_opinions_2026_12_25.py
backend/tests/test_line_prerequisites_2026_12_22.py
backend/tests/test_line_replay.py
backend/tests/test_line_resend_c5_c10_2026_12_22.py
backend/tests/test_line_timing.py
backend/tests/test_line_unjudgeable_photo_2026_12_22.py
backend/tests/test_listed_use.py
backend/tests/test_local_host_remote.py
backend/tests/test_local_host_remote_assistant.py
backend/tests/test_local_location_recovery.py
backend/tests/test_local_trace.py
backend/tests/test_local_training_process.py
backend/tests/test_local_web_backup_restore.py
backend/tests/test_local_web_cli.py
backend/tests/test_local_web_projects.py
backend/tests/test_local_web_state.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_manual_earlier_copies_2026_12_25.py
backend/tests/test_map_content_2026_12_23.py
backend/tests/test_mask_exchange.py
backend/tests/test_member_allowances.py
backend/tests/test_metadata_annotation_integration.py
backend/tests/test_migration_writer_snapshot_order.py
backend/tests/test_missed_evidence.py
backend/tests/test_misses_before_good_label_2026_12_24.py
backend/tests/test_model_binding_2026_12_22.py
backend/tests/test_model_files_and_the_pass_folder_2026_12_25.py
backend/tests/test_model_files_unreadable_2026_12_27.py
backend/tests/test_model_identity_after_a_move_2026_12_24.py
backend/tests/test_model_without_the_good_class_2026_12_26.py
backend/tests/test_names_of_deleted_labels_2026_12_25.py
backend/tests/test_new_user_access.py
backend/tests/test_no_page_compares_photos_2026_12_25.py
backend/tests/test_no_project_waits_for_another_2026_12_25.py
backend/tests/test_no_training_fetches_a_file.py
backend/tests/test_normal_label_revision.py
backend/tests/test_normal_label_upgrade.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_numeric_preparation.py
backend/tests/test_object_direction.py
backend/tests/test_ocr_family.py
backend/tests/test_older_anomaly_inputs_after_a_move_2026_12_24.py
backend/tests/test_older_file_loses_no_reject_2026_12_25.py
backend/tests/test_older_inspection_file_2026_12_25.py
backend/tests/test_one_checked_reading_2026_12_25.py
backend/tests/test_one_project_stops_no_start_2026_12_23.py
backend/tests/test_one_record_stops_no_map_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_one_watch_per_folder_2026_12_24.py
backend/tests/test_only_the_learned_good_class_passes_2026_12_26.py
backend/tests/test_open_request_2026_12_24.py
backend/tests/test_open_totals_2026_12_23.py
backend/tests/test_operating_model.py
backend/tests/test_operations_stage2.py
backend/tests/test_opinions_2026_12_22.py
backend/tests/test_p04_training_api.py
backend/tests/test_papers_first_page_2026_12_24.py
backend/tests/test_pass_copy_place_2026_12_22.py
backend/tests/test_pass_copy_publications_2026_12_22.py
backend/tests/test_pass_cutoff_strict.py
backend/tests/test_pass_progress.py
backend/tests/test_patch_classification.py
backend/tests/test_per_verdict_copy_files_2026_12_23.py
backend/tests/test_photo_catalogue_creation.py
backend/tests/test_photo_check_2026_12_22.py
backend/tests/test_photo_hold_gap_2026_12_22.py
backend/tests/test_photo_input_safety.py
backend/tests/test_photo_pixels.py
backend/tests/test_photo_tiles.py
backend/tests/test_polish_safety.py
backend/tests/test_pretrained_backbone_adapters.py
backend/tests/test_pretrained_file_list.py
backend/tests/test_product_data_workbench.py
backend/tests/test_progress_estimate.py
backend/tests/test_project_annotation_isolation.py
backend/tests/test_project_decision_access.py
backend/tests/test_project_roles.py
backend/tests/test_python_compatibility.py
backend/tests/test_qa_regressions.py
backend/tests/test_quality_real_data.py
backend/tests/test_quality_review_share.py
backend/tests/test_queue_in_parts_2026_12_25.py
backend/tests/test_quiet_ledger_2026_12_23.py
backend/tests/test_raw_records_tell_no_waiting_pass_2026_12_25.py
backend/tests/test_reason_of_the_photo.py
backend/tests/test_recheck_reasons_2026_12_23.py
backend/tests/test_record_recovery_2026_12_23.py
backend/tests/test_records_keep_what_judged_2026_12_25.py
backend/tests/test_region_hidden.py
backend/tests/test_registered_folder_intake.py
backend/tests/test_rejected_picture_elsewhere_2026_12_25.py
backend/tests/test_release_gate.py
backend/tests/test_released_folder_copies_2026_12_22.py
backend/tests/test_replaced_copy_2026_12_25.py
backend/tests/test_report_flow_contract.py
backend/tests/test_repro_review_ops_backup_key_marker.py
backend/tests/test_restore_ends_carried_passes_2026_12_23.py
backend/tests/test_restore_followup.py
backend/tests/test_restored_passes_2026_12_24.py
backend/tests/test_result_agreement_2026_12_25.py
backend/tests/test_retention_preview_binding.py
backend/tests/test_return_copies_2026_12_24.py
backend/tests/test_return_copy_findings.py
backend/tests/test_return_unknown_copies_2026_12_25.py
backend/tests/test_return_waiting_pass_2026_12_24.py
backend/tests/test_review_astra_walk_2026_12_19.py
backend/tests/test_review_claude_allowed_folders_2026_12_22.py
backend/tests/test_review_claude_explain_2026_12_22.py
backend/tests/test_review_claude_guard_2026_12_22.py
backend/tests/test_review_claude_perf_2026_12_22.py
backend/tests/test_review_firstuser_2026_12_19.py
backend/tests/test_review_gemini_recheck_guidance_2026_12_22.py
backend/tests/test_review_pace_2026_12_20.py
backend/tests/test_review_paint.py
backend/tests/test_review_realdata_fixes_2026_12_18.py
backend/tests/test_review_security_fixes_2026_12_17.py
backend/tests/test_review_upgrade.py
backend/tests/test_review_verdict_fixes_2026_12_18.py
backend/tests/test_review_verdict_fourth_2026_12_19.py
backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py
backend/tests/test_review_verdict_third_2026_12_19.py
backend/tests/test_rollback_set_aside_2026_12_22.py
backend/tests/test_round6_cut_2026_12_23.py
backend/tests/test_same_photos_same_split_2026_12_27.py
backend/tests/test_sample_project.py
backend/tests/test_scale_acceptance.py
backend/tests/test_second_check_draw_2026_12_22.py
backend/tests/test_second_label_2026_12_24.py
backend/tests/test_second_opinion_in_review_2026_12_23.py
backend/tests/test_second_person_and_older_file_2026_12_26.py
backend/tests/test_second_reject_holds_2026_12_25.py
backend/tests/test_secondcheck_undo_2026_12_24.py
backend/tests/test_seen_values_2026_12_24.py
backend/tests/test_self_signed_certificate.py
backend/tests/test_server_care_2026_12_22.py
backend/tests/test_server_care_systemd_2026_12_22.py
backend/tests/test_server_certificate.py
backend/tests/test_server_setup.py
backend/tests/test_service_e02.py
backend/tests/test_service_e04.py
backend/tests/test_service_e05.py
backend/tests/test_service_e07.py
backend/tests/test_service_joint_augmentation.py
backend/tests/test_service_release_eligibility.py
backend/tests/test_service_s0_06.py
backend/tests/test_service_s1_01.py
backend/tests/test_service_s1_02.py
backend/tests/test_service_s1_03.py
backend/tests/test_service_s1_04.py
backend/tests/test_service_s1_05.py
backend/tests/test_service_s1_06.py
backend/tests/test_service_s1_07.py
backend/tests/test_service_s1_08.py
backend/tests/test_service_s1_09.py
backend/tests/test_service_s1_10_types.py
backend/tests/test_service_s3_01.py
backend/tests/test_service_s3_01_annotations.py
backend/tests/test_service_s3_01_import_api.py
backend/tests/test_service_s3_01_import_job.py
backend/tests/test_service_s3_01_index.py
backend/tests/test_service_s3_01_index_annotations.py
backend/tests/test_service_s3_07.py
backend/tests/test_service_s3_08.py
backend/tests/test_service_s3_08_extensions.py
backend/tests/test_service_s4_01_legacy.py
backend/tests/test_service_s4_02_legacy.py
backend/tests/test_service_s4_04_legacy.py
backend/tests/test_service_s5_07.py
backend/tests/test_service_s5_09.py
backend/tests/test_service_s6_07.py
backend/tests/test_service_score_contract.py
backend/tests/test_service_text_encoding.py
backend/tests/test_settled_agreement_2026_12_23.py
backend/tests/test_sf_train_measured.py
backend/tests/test_sf_train_waiting.py
backend/tests/test_shared_web_review.py
backend/tests/test_shown_photo_2026_12_22.py
backend/tests/test_single_photo_door_2026_12_25.py
backend/tests/test_source_annotation_failure_binding.py
backend/tests/test_source_ci_model_lanes.py
backend/tests/test_source_coco_relative_paths.py
backend/tests/test_source_mask_annotations.py
backend/tests/test_sqlite_schema.py
backend/tests/test_sqlite_wal.py
backend/tests/test_start_folders_2026_12_24.py
backend/tests/test_stateless_graph_2026_12_23.py
backend/tests/test_stop_numbers_2026_12_23.py
backend/tests/test_storage_waits_2026_12_24.py
backend/tests/test_stored_misses_2026_12_24.py
backend/tests/test_stored_values_2026_12_26.py
backend/tests/test_studio_cli.py
backend/tests/test_team_addresses.py
backend/tests/test_team_assistant.py
backend/tests/test_team_contents_names_2026_12_23.py
backend/tests/test_team_data.py
backend/tests/test_team_data_api.py
backend/tests/test_team_operational_storage.py
backend/tests/test_team_relocation.py
backend/tests/test_team_restore_decisions.py
backend/tests/test_team_restore_photos.py
backend/tests/test_team_restore_receipts.py
backend/tests/test_team_server.py
backend/tests/test_team_sso.py
backend/tests/test_today_model_action.py
backend/tests/test_training_memory_2026_12_27.py
backend/tests/test_training_progress_history.py
backend/tests/test_training_receipt_recovery.py
backend/tests/test_training_review_regressions.py
backend/tests/test_training_state_in_project_list.py
backend/tests/test_unclear_answers_hold_2026_12_25.py
backend/tests/test_undo_recorded_as_disagreement.py
backend/tests/test_unmatched_records_2026_12_23.py
backend/tests/test_unmatched_withheld_2026_12_25.py
backend/tests/test_unproven_side_values_2026_12_22.py
backend/tests/test_unread_notices_2026_12_23.py
backend/tests/test_unreadable_action_2026_12_25.py
backend/tests/test_unreadable_evidence_2026_12_23.py
backend/tests/test_unreadable_files_2026_12_24.py
backend/tests/test_unsupported_good_2026_12_24.py
backend/tests/test_upgrade_changes_2026_12_23.py
backend/tests/test_upgrade_comparison.py
backend/tests/test_upgrade_first_start_2026_12_23.py
backend/tests/test_upgrade_opinions_corpus.py
backend/tests/test_upgrade_precheck_unread_2026_12_24.py
backend/tests/test_upgrade_return_2026_12_22.py
backend/tests/test_upgrade_return_losses_2026_12_24.py
backend/tests/test_upgrade_settings_2026_12_22.py
backend/tests/test_upright_everywhere_2026_12_22.py
backend/tests/test_v2_data_readiness.py
backend/tests/test_v2_drift.py
backend/tests/test_v2_evaluation_charts.py
backend/tests/test_v2_explanations.py
backend/tests/test_v2_field_learning.py
backend/tests/test_v2_hardening_contract.py
backend/tests/test_v2_label_io_round_trip.py
backend/tests/test_v2_model_kinds.py
backend/tests/test_v2_model_manifests.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_v2_photo_organize.py
backend/tests/test_v2_training_failures.py
backend/tests/test_verdict_enumeration.py
backend/tests/test_verdict_legacy_upgrade.py
backend/tests/test_verdict_merge_2026_12_22.py
backend/tests/test_verdict_round5_fixes_2026_12_22.py
backend/tests/test_waiting_inspection_says_so_2026_12_25.py
backend/tests/test_waiting_pass_outputs_2026_12_22.py
backend/tests/test_watch_intake.py
backend/tests/test_watch_replaced_photos.py
backend/tests/test_watch_rule_2026_12_23.py
backend/tests/test_weak_model_no_pass_2026_12_25.py
backend/tests/test_whole_flow_evaluation.py
backend/tests/test_withdrawn_history.py
backend/tests/test_workflow_impact.py
backend/tests/test_workflow_lifecycle.py
backend/tests/test_zero_escape_exporter.py
```

</details>

<details>
<summary>mvr pytest 공개 제외 마지막 파일 (20건)</summary>

```text
backend/tests/test_crosscheck_assistant_door_2026_12_25_names.py
backend/tests/test_crosscheck_deletion_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2_2026_12_24.py
backend/tests/test_crosscheck_explain_merge_2026_12_28.py
backend/tests/test_crosscheck_good_label_seams_2026_12_26.py
backend/tests/test_crosscheck_integration_repairs_2026_12_27.py
backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py
backend/tests/test_review_security_third_2026_12_22.py
backend/tests/test_review_security_third_c_au_manual_a_mounted_2026_12_23.py
backend/tests/test_review_security_third_c_fx_deploy_1_2026_12_23.py
backend/tests/test_review_security_third_c_fx_verdictout_1_2026_12_23.py
backend/tests/test_review_security_third_ft_adminops_1_2026_12_22.py
backend/tests/test_review_security_third_ft_upgradecmp_1_2026_12_22.py
backend/tests/test_review_security_third_fx_linehard_1_2026_12_22.py
backend/tests/test_review_security_third_fx_verdictout_1_2026_12_22.py
backend/tests/test_review_security_third_rc_explain_1_2026_12_22.py
backend/tests/test_review_security_third_rc_guard_1_2026_12_22.py
backend/tests/test_review_security_third_rc_line_1_2026_12_22.py
backend/tests/test_review_security_third_rc_perf_1_2026_12_22.py
```

</details>

<details>
<summary>연동 (20건)</summary>

```text
integrations/tests/test_collector.py
integrations/tests/test_commission.py
integrations/tests/test_commission_timing.py
integrations/tests/test_crosscheck.py
integrations/tests/test_crosscheck_line_2026_12_20.py
integrations/tests/test_crosscheck_line_2026_12_22.py
integrations/tests/test_line_reasons.py
integrations/tests/test_line_sequences.py
integrations/tests/test_mqtt_output.py
integrations/tests/test_no_pass.py
integrations/tests/test_no_photo_lost.py
integrations/tests/test_protocols.py
integrations/tests/test_received_result.py
integrations/tests/test_reinstall_2026_12_22.py
integrations/tests/test_replay.py
integrations/tests/test_review_claude_line_2026_12_22.py
integrations/tests/test_review_mqtt_code_2026_12_19.py
integrations/tests/test_soak.py
integrations/tests/test_spool_hold.py
integrations/tests/test_windows.py
```

</details>

<details>
<summary>가짜 서버 (32건)</summary>

```text
web/e2e/admin-frame.spec.ts
web/e2e/admin-setup.spec.ts
web/e2e/alert-mail.spec.ts
web/e2e/clock-independence.spec.ts
web/e2e/contracts-capture.spec.ts
web/e2e/contracts.spec.ts
web/e2e/copy-folder-hold.spec.ts
web/e2e/drift-watch.spec.ts
web/e2e/field-evidence.spec.ts
web/e2e/help-report.spec.ts
web/e2e/install-guidance.spec.ts
web/e2e/lifecycle.spec.ts
web/e2e/line.spec.ts
web/e2e/lost-connection.spec.ts
web/e2e/manual-capture-report.spec.ts
web/e2e/manual-capture.spec.ts
web/e2e/model-names.spec.ts
web/e2e/narrow.spec.ts
web/e2e/operation-notices.spec.ts
web/e2e/operation.spec.ts
web/e2e/project-access.spec.ts
web/e2e/review-claude-guard.spec.ts
web/e2e/review-dwell.spec.ts
web/e2e/review-photo.spec.ts
web/e2e/review-state.spec.ts
web/e2e/review-steady.spec.ts
web/e2e/review-volume.spec.ts
web/e2e/run-page.spec.ts
web/e2e/server-care.spec.ts
web/e2e/sf-admin.spec.ts
web/e2e/stage.spec.ts
web/e2e/stopped-inspection.spec.ts
```

</details>

<details>
<summary>팀 서버 (21건)</summary>

```text
web/e2e-team/accounts.spec.ts
web/e2e-team/admin-setup.spec.ts
web/e2e-team/certificate.spec.ts
web/e2e-team/class-board.spec.ts
web/e2e-team/first-guide.spec.ts
web/e2e-team/held-watch.spec.ts
web/e2e-team/label-correction.spec.ts
web/e2e-team/line-resume.spec.ts
web/e2e-team/line-review.spec.ts
web/e2e-team/open-totals.spec.ts
web/e2e-team/review-claude-guard.spec.ts
web/e2e-team/review-pace-read.spec.ts
web/e2e-team/review-waiting.spec.ts
web/e2e-team/roles.spec.ts
web/e2e-team/second-check.spec.ts
web/e2e-team/second-label-marks.spec.ts
web/e2e-team/second-label.spec.ts
web/e2e-team/server-care.spec.ts
web/e2e-team/signin.spec.ts
web/e2e-team/sso.spec.ts
web/e2e-team/team-start.spec.ts
```

</details>

<details>
<summary>실제 백엔드 (43건)</summary>

```text
web/e2e-http/admin-recovery.spec.ts
web/e2e-http/admin-setup.spec.ts
web/e2e-http/alert-mail.spec.ts
web/e2e-http/allowed-folders.spec.ts
web/e2e-http/backup-status.spec.ts
web/e2e-http/calibration.spec.ts
web/e2e-http/criterion-change.spec.ts
web/e2e-http/criterion-restriction.spec.ts
web/e2e-http/evaluation-figures.spec.ts
web/e2e-http/evaluation-sheet.spec.ts
web/e2e-http/folders.spec.ts
web/e2e-http/journey.spec.ts
web/e2e-http/label-names.spec.ts
web/e2e-http/label-tools.spec.ts
web/e2e-http/lifecycle.spec.ts
web/e2e-http/line-confirm-click.spec.ts
web/e2e-http/line-example.spec.ts
web/e2e-http/line-keys.spec.ts
web/e2e-http/line-originals.spec.ts
web/e2e-http/line-response.spec.ts
web/e2e-http/line-review.spec.ts
web/e2e-http/line.spec.ts
web/e2e-http/operation-after-changes.spec.ts
web/e2e-http/operation-reentry.spec.ts
web/e2e-http/operation-review-order.spec.ts
web/e2e-http/operation-samples.spec.ts
web/e2e-http/operation-unprocessed.spec.ts
web/e2e-http/operation.spec.ts
web/e2e-http/operations-retry.spec.ts
web/e2e-http/proposal-boxes.spec.ts
web/e2e-http/queue-recovery.spec.ts
web/e2e-http/region.spec.ts
web/e2e-http/reject-stop.spec.ts
web/e2e-http/review-pace.spec.ts
web/e2e-http/review-photo.spec.ts
web/e2e-http/review-state.spec.ts
web/e2e-http/sf-admin.spec.ts
web/e2e-http/stage-pages.spec.ts
web/e2e-http/storage-admin.spec.ts
web/e2e-http/storage-refusal.spec.ts
web/e2e-http/trends.spec.ts
web/e2e-http/viewer.spec.ts
web/e2e-http/watch-markers.spec.ts
```

</details>
