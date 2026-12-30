# 라인 잠금과 자동 합격 잠금

2026년 12월 29일. 설계는 [design-release-locks-2026-12-23.md](design-release-locks-2026-12-23.md)이고 여기서는 조건 2, 3, 4, 5를 만들었다. 조건 1, 7, 8, 9(자동 합격 잠금)는 만들어 둔 브랜치를 합쳐서 가져왔다. 두 값 `LINE`과 `AUTOMATIC_PASS`는 `backend/release_gate.py`에 있고 둘 다 닫혀 있다. 설정, 환경 변수, 명령의 인수, 요청 가운데 이 값을 여는 것은 없다.

## 1. 라인의 문과 답

라인의 주소는 로그인을 확인하기 전에 403, `line_not_offered`, "이번 버전은 라인 연동을 제공하지 않습니다."로 끝난다. 본문을 읽지 않고, 키를 찾지 않으며, 세거나 시간을 재거나 저장하지 않는다. 주소를 다르게 적어도(대소문자, 끝의 `/`, 퍼센트 표기, 겹친 `/`) 같다. 미들웨어를 지나지 않고 함수를 직접 불러도 첫 줄에서 같은 답을 한다.

|주소 (`/api/v2/projects/{id}` 다음)|답|
|---|---|
|`POST /models/{id}/infer`|403|
|`POST /line-commissioning`|403|
|`POST /line-answers/not-delivered`|403|
|`POST /inference-keys`, `PUT /inference-keys/{key}`, `POST /inference-keys/{key}/resume`|403. 화면, 도우미, 스크립트가 부르는 함수도 같다|
|`GET /inference-keys`, `DELETE /inference-keys/{key}`|전과 같다. 남은 키를 보고 회수할 수 있어야 한다|
|`PUT /line-decisions/{id}/confirmation`, `/settlement`|403|
|`GET /line-decisions/{id}/photo`, `GET /line-originals/{id}`, `GET /field/line-photos`|403|
|`GET /line-originals`, `PUT /line-originals/settings`|403. 전에는 라인 기록이 없어도 설정과 감사 기록을 썼다|
|`GET /line-response` (JSON, CSV)|403|
|`line_keys.authorize`를 직접 부름|403과 같은 문장. 키 저장소를 열지 않는다|

사진과 라인이 함께 쓰는 처리기 일곱 개(운영 현황, 재검 대기열과 그 동작, 이름표 확인 둘, 후보 보내기, 고정 평가)는 닫지 않았다. 이유는 시험 파일 `test_release_lock_line.py`의 `SHARED`에 하나씩 적었다.

**새 경로가 생기면(T2).** 시험이 서버에 실제로 등록된 경로를 모두 돌며, 처리기와 그 처리기가 부르는 함수를 따라가 라인의 코드에 닿는지 본다. 닿는데 닫힌 목록에도 이유를 적은 목록에도 없으면 실패한다. 시험 안에서 다른 이름으로 가져온 경로, 의존성으로 닿는 경로, 데코레이터로 감싼 경로를 하나씩 더해 찾아내는지 보였다.

**두 가지로 적힌 합격.** 저장된 판정은 `합격`이나 `OK`로 적혀 있을 수 있다. 합격의 중지(`Stops.reason`), 판정 목록과 그 중지의 수집, 내보내는 통보, 하루 요약이 이제 한 이름(`stored_values.PASS`)으로 두 낱말을 모두 묻는다. 하루 요약에서 저장된 라인 합격이 재검이 아니라 합격으로 세어지던 자리도 고쳤다.

**복원 뒤의 안내.** 라인이 닫혀 있는 동안에는 회수했던 키가 돌아왔고 이번 버전은 라인에 판정을 보내지 않으며 회수했던 키를 목록에서 찾아 다시 회수하라고 적는다. 라인이 열려 있으면 전의 문장 그대로다.

**예약 작업.** 라인 답의 복구, 라인 사진 정리, 응답 시간 저장소를 부르지 않는다. 시작할 때 "라인 연동이 잠겨 있어 답 복구, 라인 알림, 라인 사진 정리, 응답 시간 기록을 실행하지 않습니다."라고 한 번 적는다. 라인 입력이 멈췄다는 알림은 새로 만들지 않고, 기다리던 것과 실패한 것도 보내지 않는다. 폴더 입력, 디스크, 백업 알림은 전처럼 나간다.

**저장된 라인 합격.** 라인이 닫혀 있는 동안 `pass_stops.CONDITIONS`의 한 줄이 모든 라인 합격을 재검으로 읽는다. 조건 5 때문에 이런 기록이 있는 설치는 열리지 않지만, 그 하나에 기대지 않으려고 두었다. 두 사람 확인을 끈 동안 한 사람이 준 합격이 확인을 켠 뒤 목록, 검색, 건수, CSV, 통보에서 재검인지, 다시 보낸 요청이 거절되는지 시험했다. 보고서는 검사 하나에 대한 것이라 라인 기록이 실리지 않는다.

## 2. 라인 기록이 있는 설치가 읽는 것

라인 기록이 하나라도 있거나 이 버전보다 새로운 형식이면 열지 않는다. 데이터에는 손대지 않는다. 있는지 알 수 없으면(열 수 없는 원장이나 라인 사진의 색인, 열거할 수 없는 폴더, 어느 쪽 번호도 아닌 손상된 본문) **업데이트 전의 점검만** 거절한다. 시작, 데이터 이동, 되돌리기, 복원은 서버를 멈추지 않는다. 그 프로젝트만 전부터 있던 규칙으로 멈추고 다른 프로젝트는 일한다. `project.json`이 손상되었거나 통보 하나를 읽을 수 없다는 것은 라인에 대한 답이 아니므로 원장에 그대로 묻는다. 본문을 읽을 수 없는 기록은 번호로 본다.

|언제|읽는 문장|끝|
|---|---|---|
|업그레이드 점검, 서비스를 멈추기 전과 후|`이 버전으로 올릴 수 없는 프로젝트 \| (폴더) \| 라인 기록 N건` (또는 "판정 기록을 읽을 수 없어 라인 기록이 있는지 확인하지 못했습니다.", "더 새로운 버전이 저장한 자료입니다."), 마지막에 "라인 기록 때문에 업그레이드를 멈췄습니다. 이번 버전은 라인 연동을 제공하지 않으며, 라인 기록이 있는 설치를 열지 않습니다. 대상 버전으로 전환하거나 자료를 변환하지 않았습니다. 지금 버전을 계속 사용하거나, 새 데이터 폴더에 이 버전을 따로 설치하십시오."|종료 코드 3. 이전 버전이 계속 답한다|
|서버 시작, 앱을 직접 만드는 스크립트|같은 줄 다음에 "서버를 시작하지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."|종료 코드 1|
|`team_restore migrate`|"데이터를 옮기지 않았습니다. 이 데이터 폴더를 만든 버전으로 여십시오."|종료 코드 1|
|백업 복원, 복원 점검, 프로젝트 하나의 복원|"이 버전으로 열 수 없는 백업이라 복원하지 않았습니다. 백업 파일은 그대로입니다. 백업을 만든 버전으로 복원하십시오."|복원하지 않음|

N은 서로 다른 판정 번호의 수다. 한 판정이 여러 표에 있어도 한 번 센다. 지원하는 원장의 형식은 `backend/team_upgrade_precheck.py`의 숫자 하나(9)이고, 시험이 `carried.VERSION`과 같은지 본다. 라인 키만 있고 기록이 없는 설치는 열린다. 사진의 판정 번호 모양을 한 행을 읽을 수 없는 경우는 사진의 기록이므로 거절하지 않는다. 그런 행은 전부터 있는 복구가 다룬다. **제한:** 서버가 도는 동안 손으로 바꿔 넣은 원장에는 다음 시작 때 묻는다.

**걸리는 시간.** 한 번의 시작에서 세 자리가 이 질문을 하지만 원장은 한 번 읽는다. 읽기 전에 본 파일의 크기와 시각이 그대로일 때만 앞의 답을 쓴다. 라인 기록이 없다고 확인하면 원장 안에 표시(`line_question`)를 남기고, 다음 시작은 기록 본문을 다시 읽지 않는다. 표시는 읽은 그 트랜잭션 안에서 쓰거나, 읽은 뒤 파일이 바뀌지 않았을 때 쓴다. `decisions`에 건 트리거 두 개가 `run`이나 `watch`가 아닌 본문, 객체가 아닌 본문, `recordFormat`이 있는 본문이 들어오면 표시를 지운다. SQL로만 되어 있어 이 버전을 모르는 프로그램이 써도 지워진다. 표시나 트리거가 없거나 내용이 다르면 처음부터 다시 읽는다. 작은 표는 시작할 때마다 읽는다. 시험한 경우는 이 버전을 모르는 연결이 쓴 라인 기록, 제자리에서 바뀐 본문, 지워지거나 바뀐 트리거, 읽기와 표시 사이의 중단, 잠긴 원장이다. 사진의 번호가 많은 표에는 사진마다가 아니라 검사마다 한 번 묻는다.

기록 1,000,000건(원장 1.7 GB, 검사 하나에 사진 1,000장, 라인 기록 없음)에서 한 번의 시작이 이 질문에 쓴 시간. 개발 서버의 로컬 디스크(ext4), 다른 작업으로 부하가 30인 때다.

|시작|시간|
|---|---|
|업데이트 뒤 첫 시작, 파일이 메모리에 없음|14.7초 (부하 24일 때 9.1초). 이 가운데 표시를 쓰는 데 0.07초|
|보통의 시작|0.01~0.03초|
|보통의 시작, 파일이 메모리에 없음(서버를 다시 켠 뒤)|0.24초|
|판정 하나를 저장할 때 트리거가 더하는 시간|0.001~0.004밀리초(본문 900바이트와 3,300바이트)|

업그레이드 점검은 따로 도는 프로그램이라 서비스를 멈추기 전과 뒤에 한 번씩 더 읽는다.

## 3. 합친 브랜치에서 다시 본 곳

`JaeHongChoe/lk-series-1`을 `e4a0175d84` 하나로 합쳤고, 겹친 곳은 합류 트리의 모양을 남겼다. `pass_invariant.decide`, `designation.model_criterion`, `field_evidence.permission`을 부르는 곳을 다시 모두 읽었다. 그 브랜치가 갈라진 뒤에 생긴 호출은 다음과 같다.

- `judge_single`과 `_single_policy`. 표본으로 뽑지 않은 사진(`undrawn`)도 같은 질문을 지난다.
- `hold_pass`. 첫 줄이 `passes_without_the_lock`이다. 잠금이 없었다면 합격이었을 사진에만 다른 중지 사유를 묻는다.
- `freeze`와 `policy_view`, `line_inference`의 두 곳, `pass_stops`의 현장 근거, `report_tables`, `localization_gate`.
- `carried.enforce_line`과 `ended_together`의 회차. 업그레이드 뒤 끝난 합격을 한꺼번에 세는 자리다.
- `_present`와 `evidence_check_running`. 근거를 확인하는 중이라는 답이 잠금보다 먼저 나온다.

잠금 하나 때문에 멈춘 사진의 코드는 `pass_candidate_held`이고 문장은 잠금의 문장이다. 출처가 `upgrade`인 평가는 모델을 다시 학습할 때까지 자동 합격을 열지 않는다. `stored_pass_facts`를 읽는 곳은 하나(`pass_progress.py`)를 빼고 모두 `model_criterion`을 지난다. 그 하나도 이 평가로는 조건을 채운 것으로 보이지 않게 했다(`e638c5f8e7`). 시험은 두 값을 열고 돈다.

잠금 때문에 드물던 경우가 흔해져 고친 곳이 둘 있다. 검사 영역이 바뀐 사진은 잠금이 있어도 그 까닭을 먼저 적는다. 모델이 보류한 사진에서 사람이 유일한 판정을 되돌린 뒤 더 오래된 검사 파일이 돌아오면, 업데이트 뒤 첫 시작이 그 사진을 아무도 하지 않은 불합격으로 적었다. 이제 재검으로 남는다(`record_recovery._explains`). 자동 합격이 닫히면 모든 사진이 이 경우에 해당한다.

### 합류 트리를 다시 받은 뒤 (`4c79fc4939`)

바탕 `57b8f78057` 뒤에 들어온 경로, 도우미의 승인 카드, 다른 시스템으로 나가는 파일, 건수를 읽고 합격을 내주거나 라인을 권하는 새 자리가 있는지 보았다.

- **찾아서 닫은 것 하나.** 검사 요약, 전체 현황, 오늘, 확인할 목록, 검색, 추이가 이제 한 곳(`held_now`)에 묻는다. 그곳은 연결되지 않은 불합격, 변화 감지, 같은 사진의 불합격만 알고 자동 합격 잠금은 몰랐다. 들어온 때의 기록이 없는 옛 합격은 변화 감지 때문에 이미 재검으로 세지만, 그 기록이 있는 합격은 목록에서 재검이면서 건수에서는 합격이었다. 이제 잠금이 닫혀 있으면 모델만의 합격을 모두 재검으로 세고 확인할 목록에 넣는다. 같은 사진에 사람의 불합격이 있으면 그 까닭을 먼저 적는다.
- **새 라인 경로 하나.** `GET /line-decisions/{id}/pass-basis`는 `line-` 아래에 있어 문에서 403이다.
- **새 경로 가운데 합격을 내주지 않는 것.** 변화 감지의 `watch/passes`와 `watch/recheck`는 이미 나간 합격을 사람에게 돌려보낸다. 사진 수, 사진 제외, 검사 목록, 이름표 설명, 평가 도표 미리 보기는 판정을 만들지 않는다.
- **도우미의 카드.** 합격을 적는 카드는 만들지 않는다. 라인 키의 카드는 회수뿐이다. 다만 그 카드의 "장비를 다시 연결하려면 새 라인 키가 필요합니다."(`approval_loss.py`)는 이번 버전에서 새 키를 발급하지 않으므로 화면을 맡은 작업이 고친다.
- **사본, 통보, 내려받기.** 새 형식은 없다. 문자 읽기 묶음은 두 값을 열어도 합격을 내지 않게 했다. 다른 묶음과 같고, 양쪽의 규칙 가운데 엄격한 쪽이다.

### 합격 1,000,000건이 모두 재검일 때 걸린 시간

이번 버전에서는 모델이 혼자 합격시킨 이전 기록이 전부 재검이 된다. 검사 200건에 나눈 합격 1,000,000건으로 화면의 요청을 잰 값이다(`backend/tests/bench_held_passes_2026_12_29.py`, 개발 서버, 단위 초, 처음 한 번과 그 뒤 세 번). 같은 서버에서 다른 시험이 함께 돌고 있었다. 1분 부하는 막는 것이 없을 때 28~42, 이번 버전일 때 25~26이었다.

|요청|막는 것이 없을 때: 가운데 / 가장 느림|이번 버전: 가운데 / 가장 느림|보류된 합격을 읽는 범위|
|---|---|---|---|
|검사 하나(사진 5,000장)|0.16 / 0.23|0.15 / 0.19|그 검사만|
|검사 안에서 재검, 합격으로 거르기(사진 한 장인 검사)|0.08, 0.09 / 0.09|0.06, 0.08 / 0.09|그 검사만|
|검사 목록|0.37 / 0.51|1.06 / 1.21|목록에 보이는 검사마다|
|전체 현황|0.65 / 1.14|**2.18 / 2.77**|모든 검사, 전부|
|전체 현황의 하루|0.85 / 1.11|1.22 / 1.48|그날의 기록|
|오늘|0.08 / 0.08|0.90 / 1.00|전부(`waiting_models`, 검사마다 묶어 셈)|
|확인할 목록 / 1,000건 뒤|0.08, 0.05 / 0.08|0.43, 1.79 / 1.97|앞에서부터 보이는 곳까지|
|검색: 재검|**42.2 / 43.3**|0.55 / 0.60|전부(임시 표로 옮김)|
|검색: 합격|0.12 / 0.13|1.16 / 1.27|전부(임시 표로 옮김)|
|추이 30일|0.11 / 0.13|1.04 / 1.31|전부(임시 표로 옮김)|
|변화 감지 30일|**72.3 / 98.0**|**113.4 / 113.9**|기간의 모든 기록을 본문까지|

- 잠금 때문에 2초를 넘은 것은 전체 현황 하나다. 검사 200건의 수를 검사마다 따로 센다.
- 변화 감지 화면은 잠금이 없어도 1분을 넘는다. 하루씩 모든 기록의 본문을 읽기 때문이다(`drift.day_rows`). 재검이 거의 없는 프로젝트의 재검 검색도 전부를 훑어 수십 초가 걸린다. 둘 다 이 작업 전부터 있던 것이고 고치지 않았다.
- 무엇이 막는지 묻는 일 자체는 0.05초다.
- 업데이트 뒤 처음 색인을 채우는 데 이 양에서 232초와 406초가 걸렸다. 그동안의 건수는 아래에 있다.

### 색인을 채우는 동안과 장부가 없을 때 (R682, H1~H4, H8)

업데이트 뒤 기록의 색인을 채우는 동안, 색인보다 새 기록이 2,000건을 넘을 때, 그리고 장부 파일이 없을 때에는 어떤 합격을 멈춰야 하는지 싸게 알 수 없다. 이제 그동안에는 모델이 혼자 준 합격을 모두 재검으로 센다. 사람이 준 합격은 그대로 합격이다. 어느 화면, 파일, 답도 사진 자체의 판정보다 합격을 많이 말하지 않는다.

**합계를 읽는 출구:** 검사 요약과 그 필터, 검사 목록, 개요, 오늘, 확인 목록, 검색, 추이, 지운 검사의 요약. 보고서, 판정 파일, 알림, 사본, 프로젝트 삭제는 사진마다 묻는다.

|항목|전|지금|
|---|---|---|
|H1. 색인보다 새 기록이 2,000건을 넘음|색인이 완전하다고 보고 새 기록의 합격을 셈|색인이 완전하지 않다고 보고 모두 재검|
|H2. 장부 파일이 없는 프로젝트의 검사 답(`GET` 검사 한 건)|HTTP 200, 합격 1, 재검 없음. 사진 한 장의 답은 재검|HTTP 200, 재검 1. 사진 한 장의 답과 같음|
|H2. 같은 프로젝트의 검사 목록, 개요, 지운 검사의 요약|합격 1|재검 1|
|H3. 업데이트 뒤 색인을 채우는 동안|확인 목록과 오늘은 이전 합격을 빠뜨리고, 추이와 검색은 합격으로 셈|모두 재검으로 셈. 기록 수도 세지 못한 큰 장부(20,000건 초과)는 확인 목록이 503 `records_preparing`|
|H4. 읽는 사이에 불합격이 저장됨|앞뒤 두 순간이 한 답에 섞일 수 있음|한 순간의 답이거나, 다시 셈. 세 번 모두 바뀌면 503 `settings_changing`|
|H8. 드리프트 감시가 본 장부|다른 연결로 다시 읽어 다른 순간일 수 있음|답을 만든 연결이 읽은 장부로 물음|

H2에서 첫 검토자의 시험은 장부가 없는 프로젝트에 잠금 이유와 합격 0을 요구한다. 지금 답이 그렇다. 그 시험이 옳은 이유로 계속 실패할 경우는 알지 못한다. 업데이트 뒤 첫 시작은 장부를 검사 파일에서 다시 만들므로, 장부가 없는 상태는 그 전이나 파일을 잃은 때뿐이다.

**H4에서 한 번의 읽기로 묶은 곳.** 하루 요약은 멈춘 합격과 기록을 한 트랜잭션에서 읽는다. 추이와 검색은 전부터 그랬다. 검사 목록, 개요, 변화 보고서는 검사마다 파일이 따로 있어 한 트랜잭션으로 묶을 수 없다. 장부를 오래 열어 두면 판정을 저장하는 사람이 503을 받으므로, 앞뒤를 견주고 달라졌으면 다시 센다. 확인 목록(`review_queue.py`, `waiting_rows`)은 두 사람 확인 작업이 한 트랜잭션으로 고쳤고 `dd30d8f05e`에서 합쳐졌다.

**고치기 전 코드에서의 시험.** 합친 줄기 `2ae3f154cb`에 새 시험 파일만 넣고 돌렸다.

|시험|이전 코드에서 실패|이전 코드에서 통과|
|---|---:|---:|
|색인, 장부 없음(H1~H3)|38|27|
|한 순간의 답(H4, H8)|7|1|
|라인 요청의 번호(R693)|8|0|

한 순간의 답에서 양쪽 모두 통과하는 1건은 전부터 장부 하나만 한 번에 읽던 출구다. 색인 시험에서 양쪽 모두 통과하는 27건은 사람이 준 합격과, 기록 자체가 이미 재검인 상태다. 수리가 지나쳐 사람의 합격까지 재검으로 바꾸지 않는지 지킨다.

**시간.** 합격 1,000,000건, 검사 200건에서 다시 쟀다(같은 벤치, 개발 서버, 초, 가운데 / 가장 느림, 1분 부하 28~55).

|요청|색인이 찼을 때|색인을 채우는 동안|기록 수도 세기 전|
|---|---|---|---|
|검사 하나와 그 필터|0.11 이하 / 0.13|0.10 이하 / 0.10|0.10 이하 / 0.15|
|검사 목록|0.31 / 0.47|0.32 / 0.35|0.35 / 0.42|
|전체 현황 / 그날|0.89, 0.94 / 1.17|0.77, 1.03 / 1.70|0.62, 0.89 / 0.96|
|오늘|0.90 / 1.41|**32.3 / 35.1**|**29.1 / 30.0**|
|확인할 목록 / 1,000건 뒤|0.31, 2.00 / 2.59|**33.7, 28.5 / 35.7**|**41.9, 38.7 / 42.2** 뒤 503|
|검색 재검, 합격|0.62, 0.66 / 1.01|0.55, 0.86 / 0.92|4.1, 4.4 / 4.7 뒤 503|
|추이 30일|0.82 / 0.91|1.37 / 1.62|4.19 / 4.50|
|변화 감지 30일|3.31 / 3.84|3.26 / 3.39|4.01 / 4.43|

이만한 장부에서 오늘과 확인할 목록은 색인이 다 찰 때까지 30~40초가 걸린다. 색인이 없으면 이 두 화면의 앞선 질문이 장부 전체를 읽기 때문이다(`waiting_records.unread`, `photo_candidates`). 세기 전에 거절하는 답도 이 읽기 뒤에 나와서 그만큼 늦다. 이 읽기는 이 작업 전부터 있었고 고치지 않았다. 20,000건에서는 두 화면 모두 약 1.2초 이하다. 색인을 채우는 일은 업데이트 뒤 한 번이고, 이 양에서 4~7분이었다. 이 문단과 위의 표는 `84804cc527`까지의 값이다. 그 뒤 `3b9deb924a`에서 두 화면의 기다림을 약 4초로 제한했다(8절의 R740).

### 답을 받지 못한 라인 요청 (R693)

- 요청이 도착하면 모델을 돌리기 전에 판정 번호와 사진 해시를 한 번의 저장으로 남긴다. 저장하지 못하면 모델을 돌리지 않는다.
- 소유가 남은 3건은 서버를 다시 시작해야만 풀렸다. 그동안 라인은 503 `decision_pending`을 받았다. 이제 요청이 끝나면 바로 풀린다. 그 순간 장부가 잠겨 있으면 프로세스가 기억해 두고 다음 순회에서 저장하며, 그 사이에 다시 온 요청도 받는다.
- 해시가 없던 4건은 키를 잡은 직후 장부가 잠긴 경우다. 이유 `processing_failed`가 해시보다 먼저 정해졌다. 이제 사진을 읽은 직후 해시를 넣는다.
- 답을 받지 못한 요청을 900초 동안 아무도 다시 보내지 않으면, 받은 번호 그대로 재검 기록이 된다. 이유는 `processing_failed`다.
- 503 답의 `details.decisionId`, 다시 보낸 요청의 답, 기록은 모두 같은 번호다. 보낸 쪽이 결과를 찾는 방법은 설명서 `line-connection.md` 6.4에 있다.

### 첫 검토자의 시험 파일 (`test_crosscheck_heldjoin_2026_12_30.py`)

첫 검토자가 01-04까지 다시 읽을 수 없어 조정자가 정한 대로 고쳤다(`561975d287`, 이 파일만). 이전 코드(`2ae3f154cb`에 이 파일만)에서 아홉 건 모두 실패했고, 수리한 코드에서는 여덟 건이 통과했다. H5는 그때 예상 실패였고, 두 사람 확인 작업을 합친 뒤에는 필요 없어 빠졌다.

|시험|지금|
|---|---|
|H1|기대를 바꿈. `held.ready`를 더 요구하지 않는다. 이만큼 새 기록이 있으면 색인을 완전하다고 보지 않기 때문이다. 이전 코드의 답은 합격 5, 검색 5, 멈춘 수 2,000|
|H2|예상 실패 표시만 뗌|
|H3, 색인이 차지 않았을 때 다른 곳의 불합격|예상 실패 표시만 뗌|
|H3, 잠긴 버전에서 채우는 동안|예상 실패 표시만 뗌|
|H4, 모델의 합격|형식을 바꿈. 사람이 요약 곁에서 저장하고 장부를 기다린다. 두 읽기가 한 트랜잭션이라 그 안에 끼어드는 저장은 이제 잠긴 장부에 걸린다. 이전 코드의 답은 앞도 뒤도 아닌 합격 1, 불합격 1|
|H4, 사람의 합격|위와 같음|
|H5, 지운 마지막 줄|두 사람 확인 작업이 고쳤고 그쪽이 시험을 뺐다. 목록을 한 순간에 읽는다|
|H8, 앞 절반|예상 실패 표시만 뗌|
|손으로 합친 곳의 거래|형식을 바꿈. `stops.ledger`는 연결이 아니라 그 연결이 읽은 장부다. 감시가 읽는 동안에도 그 뒤에도 두 번째 연결을 열지 않는지 묻는다. 이전 코드는 읽은 뒤에 두 번째 연결을 연다|

### 두 사람 확인 작업과 합치며 정한 것 (`dd30d8f05e`)

|파일|정한 것|
|---|---|
|`held_now.py`|한 검사에서 멈춘 수는 그쪽의 `Held.counted`(`trend_run_passes`)가 말한다. 그 수를 쓸 수 없으면 이쪽의 `Held.inside`가 검사의 사진마다 묻는다. 그 자리에서 `Held.of`로 묻던 길은 뺐다. 목록은 그쪽의 `waiting_rows`가 한 트랜잭션에서 읽고, 나눠 읽던 이쪽의 길은 뺐다. 색인을 채우는 동안의 규칙(`rest`, `passes`)과 `LedgerSeen`, `Moment`는 이쪽 것이다. 이름이 겹친 이쪽의 `counted`는 `facts`로 바꿨다. 큰 장부의 거절은 `_countable` 하나가 두 목록에 함께 쓰인다|
|`home_summary.py`|이쪽의 `at_one_moment`를 남기고, 그 읽기가 그쪽의 `sums=True`를 쓴다|
|`inspection.py`|`status`는 그쪽의 `_held_together`를 쓰고, 그 안에서 수를 쓸 수 없을 때의 길만 `inside`다. 검사 목록은 이쪽의 `at_one_moment`로 읽는다|
|`test_crosscheck_heldjoin_2026_12_30.py`|H5, H6, H7과 H8의 뒤 절반은 그쪽, 나머지는 이쪽 것이다|

`test_held_numbers_2026_12_30.py`는 두 번째 길을 `of` 대신 `inside`로 지켜본다. 묻는 것은 같다.

## 4. 이전 버전이 자동으로 합격시킨 사진의 사본

업데이트한 뒤 첫 시작에 합격 폴더를 떠나 지금 판정의 폴더로 간다. 설계의 D7을 이렇게 고쳤다.

- 나가기만 한다. 이 일로 합격 폴더에 들어가는 파일은 없고, 다른 폴더에 있던 사본은 그대로 둔다.
- 첫 시작에 한 번 세어 관리자에게 수 하나와 목록 하나를 보이고, 받는 곳마다 통보 하나를 보낸다. 이어받은 합격의 종료, 모델 파일의 변경, 잠금이 같은 업데이트에 들어 있어도 하나다. 수, 목록, 메일은 합격이라고 적힌 기록을 모두 비교해 센다. 이전 버전이 받는 쪽에 알리지 않은 합격도 들어간다. 기계가 받는 통보의 수는 그쪽에 알렸던 합격만 센다. 같은 업데이트의 앞선 변경이 이미 끝낸 합격은 두 번 세지 않는다.
- 받는 쪽이 오래전에 가져간 파일은 그 수에 들어간다. 파일마다 알리지 않는다. 파일 수백 개 가운데 절반이 없는 경우로 시험했다.
- 시작은 옮기기를 기다리지 않는다. 도중에 멈추면 다음 시작에 이어서 옮긴다. 일곱 지점에서 멈추고 다시 시작해 보았다(목록을 쓰기 전, 첫 이름 바꾸기 전, 이름을 바꾸는 도중, 드라이브가 확정하기 전, 첫 기록 전, 기록하는 도중, 기록 묶음 사이). 어느 지점에서도 잃거나 되돌아온 파일이 없고, 다음 시작 뒤에는 모두 재검 폴더에 있으며, 그다음 시작은 아무것도 바꾸지 않는다(`test_a_stop_while_the_copies_of_an_earlier_release_leave`).
- 만든 기록(영수증)이 없는 사본은 제품이 알 수 없어 그대로 남는다. 제한에 이미 적혀 있다.
- 이전 버전으로 되돌려도 저절로 합격 폴더로 돌아가는 파일은 없다. `upgrade_return.py`는 파일을 꺼내기만 한다.

**걸리는 시간.** 사본 100,000개(판정별 복사 폴더 50개에 2,000개씩), 개발 서버의 로컬 디스크(ext4), 다른 작업으로 부하가 32~51인 때다. 제품의 프로젝트 시작 함수를 부른 순간부터 쟀다.

|시작한 뒤|시각|
|---|---|
|프로젝트의 시작이 끝나고 첫 화면(프로젝트 목록)이 답함|15.2초|
|판정 목록, 운영 현황이 답함|15.4초, 15.6초 (응답 하나에 0.1~0.2초)|
|첫 폴더의 사본이 나감|약 84초. 그 전 1분 남짓은 기록 100,000건을 비교하는 시간이다|
|합격 폴더가 모두 빔|135초|
|옮긴 자리의 기록이 모두 끝남|958초(16분)|

합격 폴더가 비기 전에도 화면과 내보내기는 이미 재검이라고 말한다. 자료는 제품이 검사하고 복사한 2,000장을 새 이름, 새 폴더로 49번 더 만들어 채웠다. 폴더와 파일의 번호도 새것으로 적었다. 끝난 뒤 파일 100,000개가 모두 재검 폴더에 있고, 목록도 모두 재검이며, 어긋난 것으로 적힌 사본은 없다. 사진은 작은 시험 그림이라 큰 사진에서는 기록에 걸리는 시간이 늘어난다. 이름을 바꾸는 시간은 사진 크기와 관계없다.

재는 동안 고친 것이 하나 있다. 사본이 옮겨진 자리를 적는 저장소(`inspection-copies.sqlite`)에 파일마다 따로 저장하고 있었다. 한꺼번에 수천 개가 떠나면 이 저장소가 몇 분 동안 잠겼다. 그동안 운영 현황은 10초를 기다린 뒤 오류로 답했고, 다음 폴더의 사본은 합격 폴더에서 나가지 못하고 기다렸다. 이제 기다리는 것을 500개까지 한 번에, 같은 순서로 적는다(`copy_records.drain`). 한 번에 적지 못하면 전처럼 하나씩 적는다. 6,000개에서 합격 폴더가 모두 빌 때까지 376초가 7초로, 기록까지 끝날 때까지 401초가 63초로 줄었고, 운영 현황은 그동안 0.1초에 답했다.

**설명서에서 따라 바뀌어야 할 문장** (설명서는 다른 작업이 맡는다)

- `administrator.md`의 "업데이트로 재검이 된 사진도 확인하십시오." 항목: 재검이 되는 까닭의 목록에 "모델이 혼자 합격시킨 사진"이 빠져 있다.
- 같은 문서의 "이전 버전에서 이어받은 합격은 업데이트 뒤 처음 시작할 때 모두 재검으로 바꿉니다." 항목: 업데이트 전 점검의 `업그레이드 시 라인 합격 확인 예정`은 이제 나오지 않는다. 라인 기록이 있으면 그 앞에서 멈춘다.
- 같은 문서에서 복원 뒤의 목록을 `사용할 수 있는 라인 키`로 부르는 두 곳: 닫힌 버전의 이름은 `회수하지 않은 라인 키`다. 관리 화면의 복원 안내(`web/src/messages.adminSetup.ts`)도 전의 문장이다.
- 받는 쪽이 가져간 파일은 운영 현황에 줄을 남기지 않는다고 적어야 한다. 수에는 들어 있다.
- 업데이트 안내와 `docs/deploy.md` 6절에 넣을 문장은 설계 7.3절에 있다. "이전 버전이 자동으로 합격시킨 사진의 사본은 업데이트한 뒤 처음 시작할 때 합격 폴더에서 재검 폴더로 옮겨집니다. …"

## 5. 화면

조건 6, 10, 11, 12의 화면과 설명서는 다른 작업이 맡는다. 여기서는 거절 때문에 오류로 보일 자리에 서버의 한 문장만 넣었다. 라인 키 카드는 서버의 문장을 그대로 보이고, 라인 응답 시간과 저장 공간의 라인 사진 칸은 `다시 시도` 단추 없이 같은 문장을 보인다. 운영 현황은 오류 없이 열린다. 다만 그 화면은 아직 라인 사진 보관 상태를 물어 403을 받고 아무것도 표시하지 않는다. 이 요청은 화면을 맡은 작업이 없앤다.

네 화면(라인 키, 라인 응답 시간, 저장 공간, 운영 현황)을 1366×768과 1920×1080에서 열어 보았다. 문장은 한 번 나오고, 오류 상자와 `다시 시도` 단추는 없으며, 잘리거나 겹친 곳도 없다. 화면을 맡은 작업에 남는 것이 있다. 라인 키 카드에는 키를 발급하는 칸과 "장비를 연결하려면 … 키를 발급하십시오."라는 안내가 아직 있고, 라인 응답 시간 화면에는 기간 단추가 남아 있다. 저장 공간의 "라인에서 받은 사진을 받은 그대로 보관합니다."도 이번 버전에는 맞지 않는다.

## 6. 잠금이 막지 않는 것

- **로컬 시작.** 이 작업에 들어 있지 않다. `python -m backend.main`, `python -m backend.web`, 데스크톱 앱은 아직 시작한다. 라인의 주소는 여기서도 거절되고 라인 기록이 있는 데이터는 여기서도 열리지 않는다. 그러나 이전 화면의 흐름 검사는 `pass_invariant.decide`를 지나지 않고 최종 합격을 낸다. 이전 검사의 저장, 조회, CSV와 흐름 묶음 내보내기도 닿는다. 외부 프로젝트를 여는 길도 열려 있다.
- 사람의 합격. 사람이 불량을 합격으로 확정하는 것은 두 사람 확인을 켰을 때만 다른 사람이 본다.
- 이미 나간 파일, 내려받은 CSV와 보고서, 이미 보낸 통보.
- 이전 버전으로 되돌린 뒤. 이전 코드가 돌므로 그 규칙이 적용된다.
- 설치된 파일을 고치거나 다른 시작 코드를 쓰는 사람.
- 이제 거절을 받는 개발 도구: `scripts/benchmark_line_inspection.py`, `scripts/rebuild/measure_inspection_throughput.py`, `scripts/rebuild/gateway_line_driver.py`, `scripts/rebuild/measure_drift_watch.py`, `scripts/acceptance/browser.mts`의 라인 부분. 라인을 여는 버전에서 다시 쓴다.

## 7. 시험

### 두 값을 이름으로 여는 시험

`opened_release`를 부르는 파일은 292개다(`git grep -l opened_release -- 'backend/tests/test_*.py'`, `49645cb2fd`에서 셈). 95개는 파일 전체를, 197개는 그 기능에 관한 시험 함수나 준비 단계만 연다. 나머지는 모두 나가는 값으로 돈다. 지우거나 건너뛰거나 예상 실패로 바꾼 시험은 없다.

아래 무리의 수는 281개였을 때(`202b5bd480`) 센 것이다. 그 뒤에 12개가 더해지고 하나가 빠졌다. 더해진 것은 다른 작업의 시험과 R682, H4, R693의 시험이다.

|무리|파일|여는 까닭|
|---|---|---|
|라인의 요청, 답, 키, 사진, 확인, 시간|59|라인의 기능 자체를 시험한다. 닫힌 버전에서는 첫 요청이 403이다|
|합격 폴더의 사본|26|모델이 혼자 합격시킨 사진의 사본이 합격 폴더에 들어가고 나오는 규칙이다. 닫힌 버전에서는 들어가는 파일이 없다|
|이전 기록, 오래된 검사 파일, 업데이트, 복원|42|모델이 모든 사진을 합격시키는 상황에서 사람의 불합격이 사라지지 않는지, 이전 버전이 준 합격이 언제 끝나는지 본다|
|모델 혼자의 합격을 여는 조건과 끝내는 것|47|현장 근거, 드리프트, 검사 영역, 모델 파일, 이름표, 이름이 바뀐 양품 이름표, 표본이 합격을 열거나 멈추는지 본다|
|같은 판정이 모든 출구에서 같은지|107|목록, 파일, 보고서, 통보, 두 사람 확인이 모델이나 라인의 합격을 같게 말하는지 본다. 합격이 없으면 견줄 것이 없다|

열기 전에 시험마다 무엇을 묻는지 읽었다. 실패하지만 잠금을 묻지 않는 시험은 열지 않고 원인을 고쳤다(3절의 두 곳, 하루 요약, 조건 5의 넷). 한 시험 안에서 한 경우만 해당하면 그 경우만 연다.

경로와 역할의 표를 모두 도는 시험(`test_acceptance_route_matrix`, `test_v2_hardening_contract`, `test_team_addresses`, `test_project_roles`)은 나가는 값과 연 값에서 모두 돈다. 자식 프로세스를 쓰는 시험은 부모의 값을 코드 첫 줄로 받는다(`backend/tests/release_values.py`).

브라우저 시험과 `integrations`는 `web/e2e-line/serve_opened.py`로 연 서버를 쓴다. 이 코드는 스스로 만든 임시 폴더에서만, 루프백 주소로만 열고 다른 인수를 거절한다. `.gitattributes`로 설치본에서 빠지며, `test_opened_server.py`가 만들어진 묶음에 없는지와 이 파일 말고는 두 값을 바꾸는 코드가 없는지 본다.

### 실행

**바탕 위에서 (`57b8f78057`에 이 작업만).** 처음의 넓은 실행 일부는 값이 열린 채로 돌았다. 스스로 값을 닫는 시험이 `opened_release`를 부르면, 끝난 뒤에 열린 값이 다음 시험에 남았다. 이제 모든 시험이 나가는 값으로 시작한다(`begin_as_shipped`, `7b815df1ab`). 그래서 52484842029의 수는 나가는 값의 증거로 쓰지 않는다.

|무엇|값|결과|
|---|---|---|
|잠금의 시험 10파일(서버)|나가는 값, `--shipped-release`|387 통과, 0 실패|
|`integrations`(호스팅 52517356178)|나가는 값, 라인의 시험은 연 서버|1,158 통과, 0 실패, 74 건너뜀(환경)|
|사본의 시험 63파일(호스팅 52475513675)|이름으로 엶|2,720 통과, 1 실패(이름으로 열어 고침), 41 예상 실패, 3 건너뜀|
|넓은 실행 477파일(호스팅 52484842029)|일부가 열려 있었음|15,184 통과, 132 실패, 9 오류. 141건 가운데 102건은 모두 열어도 같음(바탕의 알려진 실패), 나머지는 고침|
|공개하지 않는 시험 21파일(서버)|나가는 값, 이름으로 엶|0 실패|
|팀 화면(52469349615), HTTP 화면(52466965326), 브라우저(52470181265)|나가는 값, `OPENED` 꼬리표는 연 서버|13, 20, 85 통과, 0 실패. 건너뜀 25는 전부터 있던 것|

**합친 뒤.** 전체 시험은 조정자가 합친 줄기에서 두 가지로 돌린다. 여기서 확인한 것은 다음과 같다.

|머리|어디서, 무엇|결과|
|---|---|---|
|`49645cb2fd`|개발 서버, 62파일|2,653 통과, 0 실패, 76 예상 실패, 11 건너뜀. 한꺼번에 일곱 프로세스까지 돌려 서버 부하가 71까지 올랐던 때의 실행이다. 실패한 시험이 없어 다시 볼 것은 없었다|
|`d34eeca29a`|호스팅 52688925094, 56파일|2,074 통과, 0 실패, 14 예상 실패, 8 건너뜀|
|`bdc2e02587`|개발 서버, 호스팅에서 돌리지 않는 11파일|174 통과, 0 실패, 15 예상 실패|
|`1615a2c0f0`|호스팅 52697011119, 185파일(이 작업의 `84804cc527`과 합친 줄기 `3b9deb924a`보다 앞)|8,642 통과, 6 실패, 136 예상 실패, 34 건너뜀. 여섯 건은 아래|
|`3b9deb924a`|개발 서버, 이 작업과 가까운 6파일|138 통과, 2 실패(아래)|

`1615a2c0f0`의 여섯 건:

- `test_one_answer_one_moment_2026_12_30.py::test_an_answer_under_steady_change_is_refused_and_not_mixed`: 시험의 대역이 새 인자를 받지 않았다. `84804cc527`에서 고쳤고 그 머리에서 8건이 통과했다.
- `test_api_v2_report_cover.py::test_inspection_report_first_page_counts_corrections`: 시험의 대역이 `Held.of`만 가지고 있는데 제품은 이제 `Held.inside`를 부른다. 대역의 이름만 고쳤고 기대하는 수는 그대로다. `3b9deb924a`에 이 고침을 더해 파일 전체 55건이 통과했다.
- `test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement` 두 건: 이 작업 없이도 때때로 실패한다(8절).
- `test_crosscheck_guard_2026_12_22.py::test_wall_clock_jump`: 0.4초 한도에서 0.449초였다. 개발 서버에서 혼자 세 번 돌리면 0.03~0.05초로 모두 통과한다. 호스팅 기계의 부하로 본다.
- `test_review_verdict_fixes_2026_12_18.py::test_the_inspection_list_does_not_count_a_repeat_still_waiting_to_be_returned_as_a_pass`: 때때로 실패한다. 8절에 적었다.

`3b9deb924a`의 두 건은 `test_one_answer_one_moment_2026_12_30.py`의 `test_an_answer_under_steady_change_is_refused_and_not_mixed`와 `test_a_reject_that_comes_in_between_is_in_all_of_the_answer_or_in_nothing[first_page]`이다. 조정자의 말대로 `b495b01d26`을 쓴 작업이 고치며 여기서는 손대지 않았다. 185파일의 넓은 실행은 `3b9deb924a`에서 다시 하지 않았다.

합친 줄기를 두 번 더 병합한 뒤:

|머리|어디서, 무엇|결과|
|---|---|---|
|`1f55455321`|개발 서버, 잠금의 출구·감시·보고서 8파일|514 통과, 2 실패, 1 예상 실패|
|`0438e121db`|호스팅 52718253283, 확인 목록·보류·잠금을 묻는 84파일|5,103 통과, 4 실패, 81 예상 실패, 3 건너뜀|
|`aa66448e38`|개발 서버, 고친 시험의 파일|`test_release_lock_exits.py`와 `test_api_v2_report_cover.py` 166 통과, 1 예상 실패. `test_held_line_sample_2026_12_29.py` 6 통과|
|`6f488ecd21`(줄기 `294a77d12f` 포함)|개발 서버, 앞에서 실패한 곳의 파일|202 통과, 0 실패, 1 예상 실패. `test_one_verdict_at_every_exit.py`는 표의 시험 한 건만 돌렸다|

- `test_release_lock_exits.py::test_the_review_list_keeps_them_in_a_group_of_their_own_the_oldest_first`: 합친 목록은 모델 전체의 까닭을 한 줄로 모은다. 시험이 평가까지 끄고 있어 사진 줄이 비었다. 확인 목록을 맡은 작업도 같은 곳을 고쳐 `294a77d12f`에 들어왔다. 그쪽의 시험을 남기고 여기서 고친 것(두 시험으로 나눔)은 버렸다. 남긴 시험이 두 경우를 모두 본다.
- `test_watch_intake_2026_12_30.py::test_a_watch_that_is_behind_is_told_once_without_a_page_and_again_after_it_caught_up`: 여러 시험과 함께 돌 때 503 한 번. 혼자 네 번 돌리면 네 번 통과한다.
- `test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`: 합쳐진 `held_now.model_stops`가 출구의 표에 없었다. 줄기에도 같은 고침이 들어와 그쪽을 남겼다.
- `test_held_line_sample_2026_12_29.py`의 이전 색인 시험: 색인을 다시 만드는 동안 목록이 장부를 읽는다고 기대했다. R740의 규칙대로 503 `records_preparing`을 기대하고, 색인이 끝난 뒤 그 기록이 목록에 있는지 본다.
- 84파일의 나머지 두 실패는 위의 `test_one_answer_one_moment_2026_12_30.py` 두 건이다. 그 고침은 `294a77d12f`에 들어 있다.

합칠 때 돌릴 시험 파일(196개, `backend/tests/` 아래):

```text
test_a_lost_evaluation_starts_one_job_2026_12_25.py
test_a_page_shows_one_moment_2026_12_25.py
test_a_project_is_repaired_before_its_first_request_2026_12_26.py
test_a_stop_is_said_where_people_look_2026_12_25.py
test_acceptance_input.py
test_acceptance_line_burst.py
test_acceptance_line_key_busy.py
test_acceptance_load.py
test_acceptance_object_ids.py
test_acceptance_route_matrix.py
test_alert_mail.py
test_answer_of_the_model_2026_12_25.py
test_api_v2_detection.py
test_api_v2_home_operations.py
test_api_v2_patchcore.py
test_api_v2_report_cover.py
test_api_v2_segmentation.py
test_assistant_approval_door_2026_12_24.py
test_backup_while_writing_2026_12_24.py
test_batch_join_2026_12_25.py
test_card_ends_no_model_hold_2026_12_29.py
test_carried_decisions.py
test_closed_release_answers_2026_12_30.py
test_complete_counts_2026_12_29.py
test_copy_notices_are_told_2026_12_25.py
test_count_of_both_sides_2026_12_25.py
test_crosscheck_assistant_merge_2026_12_29.py
test_crosscheck_astra_fix_2026_12_20.py
test_crosscheck_closed_release_2026_12_30.py
test_crosscheck_comparison_2026_12_30.py
test_crosscheck_drift_2026_12_20.py
test_crosscheck_drift_merge_2026_12_29.py
test_crosscheck_drift_round2_2026_12_22.py
test_crosscheck_drift_round3_2026_12_22.py
test_crosscheck_existing_linehard_2026_12_22.py
test_crosscheck_explain_merge_2026_12_28.py
test_crosscheck_good_label_seams_2026_12_26.py
test_crosscheck_guard_2026_12_22.py
test_crosscheck_held_2026_12_28.py
test_crosscheck_heldjoin_2026_12_30.py
test_crosscheck_integration_repairs_2026_12_27.py
test_crosscheck_join_3c_2026_12_24.py
test_crosscheck_join_recheck_3_2026_12_23.py
test_crosscheck_join_recheck_4_2026_12_24.py
test_crosscheck_late_2026_12_30.py
test_crosscheck_life_2026_12_30.py
test_crosscheck_line_server_2026_12_22.py
test_crosscheck_linehard_2026_12_22.py
test_crosscheck_lineorig_2026_12_22.py
test_crosscheck_lineorig_round2_2026_12_22.py
test_crosscheck_linetime_2026_12_22.py
test_crosscheck_linetime_round2_2026_12_22.py
test_crosscheck_locks_merge_2026_12_29.py
test_crosscheck_merge_proof_2026_12_29.py
test_crosscheck_nightjoins_2026_12_30.py
test_crosscheck_notices_2026_12_30.py
test_crosscheck_paths.py
test_crosscheck_regionalign_round2_2026_12_22.py
test_crosscheck_resultcounts_2026_12_22.py
test_crosscheck_resultpage_2026_12_30.py
test_crosscheck_review_guard_2026_12_20.py
test_crosscheck_rounds_sixth_2026_12_26.py
test_crosscheck_verdict.py
test_crosscheck_verdict_round5_2026_12_22.py
test_crosscheck_verdict_round6_2026_12_22.py
test_crosscheck_verdict_second_2026_12_19.py
test_crosscheck_web_operation_2026_12_29.py
test_damaged_results_pages_2026_12_25.py
test_day_input_reads.py
test_day_one_calibration.py
test_day_one_routing.py
test_decision_summary.py
test_drift_and_cards_2026_12_29.py
test_drift_days.py
test_drift_hold_paths.py
test_drift_intake.py
test_drift_join_2026_12_23.py
test_edge_labels_2026_12_27.py
test_evaluation_identity_2026_12_29.py
test_evaluation_orientation_2026_12_22.py
test_evidence_outlook.py
test_explanation_access_2026_12_22.py
test_field_evidence.py
test_field_tally_2026_12_24.py
test_files_leave_as_one_moment_2026_12_25.py
test_first_opinion_unseen_2026_12_22.py
test_good_label_readers_2026_12_24.py
test_good_without_sample_2026_12_29.py
test_held_files_2026_12_27.py
test_held_line_sample_2026_12_29.py
test_held_numbers_2026_12_30.py
test_held_out_replay_fallback.py
test_held_passes_answers_2026_12_30.py
test_history_entries_2026_12_24.py
test_inspection_runs.py
test_journey_notices_2026_12_30.py
test_late_requests_2026_12_30.py
test_legacy_model_inputs.py
test_line_answers_2026_12_22.py
test_line_capture_2026_12_22.py
test_line_capture_evidence.py
test_line_commissioning.py
test_line_confirmation_join_2026_12_24.py
test_line_dispute_2026_12_24.py
test_line_first_reject_2026_12_22.py
test_line_good_rests_2026_12_29.py
test_line_inference.py
test_line_join_2026_12_23.py
test_line_originals.py
test_line_originals_ledger.py
test_line_pass_not_released_2026_12_22.py
test_line_pass_stop_2026_12_22.py
test_line_prerequisites_2026_12_22.py
test_line_request_leaves_its_number_2026_12_30.py
test_line_timing.py
test_line_unjudgeable_photo_2026_12_22.py
test_listed_files_2026_12_28.py
test_lock_order_2026_12_29.py
test_lost_ledger_2026_12_27.py
test_model_binding_2026_12_22.py
test_model_files_unreadable_2026_12_27.py
test_model_input_orientation_2026_12_22.py
test_model_without_the_good_class_2026_12_26.py
test_names_of_deleted_labels_2026_12_25.py
test_no_page_compares_photos_2026_12_25.py
test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py
test_older_file_loses_no_reject_2026_12_25.py
test_one_answer_one_moment_2026_12_30.py
test_one_checked_reading_2026_12_25.py
test_one_damaged_record_2026_12_29.py
test_one_project_stops_no_start_2026_12_23.py
test_one_verdict_at_every_exit.py
test_open_totals_2026_12_23.py
test_operating_model.py
test_operations_stage2.py
test_pass_line_for_several_kinds_2026_12_29.py
test_patch_classification.py
test_people_differ_2026_12_29.py
test_photo_hold_gap_2026_12_22.py
test_project_roles.py
test_queue_scale_2026_12_29.py
test_quiet_ledger_2026_12_23.py
test_reason_of_the_photo.py
test_record_recovery_2026_12_23.py
test_record_size_2026_12_30.py
test_region_hidden.py
test_release_lock_answers.py
test_release_lock_exits.py
test_release_lock_line.py
test_release_lock_line_passes.py
test_release_lock_pass.py
test_release_lock_records.py
test_reports_of_open_photos_2026_12_30.py
test_repository_checks.py
test_result_facts_2026_12_30.py
test_review_astra_walk_2026_12_19.py
test_review_claude_drift_2026_12_22.py
test_review_claude_guard_2026_12_22.py
test_review_counts.py
test_review_firstuser_2026_12_19.py
test_review_list_grows_2026_12_30.py
test_review_pace_2026_12_20.py
test_review_security_fifth_2026_12_30.py
(공개 실행에서 빼 둔 파일 3개)
test_review_verdict_fixes_2026_12_18.py
test_review_verdict_fourth_2026_12_19.py
test_review_verdict_fourth_fixes_2026_12_20.py
test_review_verdict_third_2026_12_19.py
test_scale_requests_2026_12_29.py
test_second_person_rows_2026_12_29.py
test_stored_values_2026_12_26.py
test_sums_while_the_index_is_filled_2026_12_30.py
test_team_operational_storage.py
test_today_model_action.py
test_unmatched_records_2026_12_23.py
test_unmatched_withheld_2026_12_25.py
test_unproven_side_values_2026_12_22.py
test_unreadable_action_2026_12_25.py
test_unreadable_evidence_2026_12_23.py
test_unreadable_files_2026_12_24.py
test_unsupported_good_2026_12_24.py
test_v2_hardening_contract.py
test_v2_operation_trends.py
test_v2_training_failures.py
test_verdict_enumeration.py
test_verdict_merge_2026_12_22.py
test_verdict_round5_fixes_2026_12_22.py
test_waiting_inspection_says_so_2026_12_25.py
test_waiting_pass_outputs_2026_12_22.py
test_waiting_passes_have_a_place_2026_12_25.py
test_waiting_photo_facts_2026_12_30.py
test_watch_intake.py
test_watch_intake_2026_12_30.py
test_weak_model_no_pass_2026_12_25.py
```

## 8. 남은 것

- 설계의 조건 6, 10, 11, 12와 설명서는 다른 작업이 맡는다. 설명서에서 바뀌어야 할 문장은 4절에 있다.
- 운영 현황이 라인 사진 보관 상태를 묻는 요청(403)은 화면을 맡은 작업이 없앤다.
- 로컬 시작을 거절하는 일(설계 1.6절)은 이 작업에 들어 있지 않다. 그때까지 닿는 것은 6절에 있다.
- 사람에게 가는 `passes_changed` 메일이 한 번의 시험 실행에서 같은 내용으로 두 번 나간 적이 있다. 같은 시험을 13번 되풀이했으나 다시 나오지 않았고 까닭은 찾지 못했다. 같은 변경에 같은 받는 곳이면 한 번만 넣게 막아 두었다.
- 등록한 폴더가 다른 폴더로 바뀌어 옮길 수 없는 사본이 수천 개이면, 서버는 1분마다 하나씩 다시 확인하며 그 일을 계속한다. 전부터 있던 동작이고 시험 자료 2,500개에서 보았다.
- **R740은 합친 줄기 `3b9deb924a`에 들어갔다(다른 작업).** 큰 장부의 색인을 채우는 동안 오늘과 확인할 목록이 약 4초를 기다린 뒤 503 `records_preparing`으로 답하게 바꾼 것이다. 까닭과 시험은 `docs/rebuild/list-waits-2026-12-30.md`에 있다. 그 전의 값은 1,000,000건에서 오늘 32초, 확인할 목록 34초, 세기 전의 거절은 약 40초 뒤이고 20,000건에서는 약 1.2초였다. 느린 질문은 `waiting_records.unread`와 `photo_candidates`이고 이 작업에서는 바꾸지 않았다. 바뀐 뒤의 1,000,000건은 다시 재지 않았다. `3b9deb924a`의 오늘과 확인할 목록 화면은 30초마다 다시 묻는다(`useToday.ts`, `TodayQueue.tsx`). 이 거절 코드를 이름으로 구별하는 곳은 `web/src/api/routingForecast.ts`뿐이라, 두 화면에 정리 중임을 따로 알리는 문장은 코드에서 찾지 못했다. 화면을 띄워 확인하지는 않았다.
- `test_model_files_unreadable_2026_12_27.py::test_neighbour_and_replacement`는 이 작업 없이도 때때로 실패한다. 합친 줄기 `90cb2ecc0e`에서 두 번 돌려 두 번, `2ae3f154cb`에서 두 번 가운데 한 번, 이 작업에서 두 번 돌려 두 번 한 건 이상 실패했다. 첫 화면의 이웃 프로젝트 줄이 두 번 읽는 사이에 달라진다.
- **긴 읽기가 검사 하나를 붙잡고 있으면 검사 목록 전체가 503이 될 수 있다.** 한 검사의 파일을 오래 읽는 동안 그 검사로 되돌림이 저장되려 하면 목록이 약 5초를 기다리고, 때로는 `record_file_in_use`로 거절한다. 합격으로 잘못 보이지는 않는다. 같은 시험을 되풀이하면 작업의 바탕 `57b8f78057`에서 8번 모두 200, R682 전인 `2ae3f154cb`에서 8번 가운데 2번이 503, `3b9deb924a`에서 2번 가운데 1번이 503이었다. 바탕에서도 5초를 기다린 때가 있다. 거절은 파일을 처음 읽는 곳(`record_wait.first`)에서 났다. R682부터의 변경이 만든 것은 아니고, 어느 변경이 만들었는지는 확인하지 않았다. 기다리는 한도를 맡은 작업이 정할 일로 남긴다.
- **잠금으로 멈춘 이전 합격은 확인 목록에 두 가지로 나온다.** 잠금만 까닭이면 사진마다 한 줄이고 오래된 것부터다(`earlierPass`). 모델 전체의 까닭도 있으면(운영 모델, 기준, 영역, 모델 파일, 평가) 사진 줄에서 빠지고 까닭마다 한 줄과 장수로만 나온다(`modelStops`, `docs/rebuild/list-waits-2026-12-30.md`의 규칙). 그 까닭을 풀어도 잠금은 남으므로 사진은 그때 다시 한 장씩 목록에 나온다. 두 경우를 `test_release_lock_exits.py`의 한 시험이 차례로 확인한다. **화면은 이 머리에 없다.** `web/src`에서 `modelStops`는 만들어진 형식 파일에만 있어, 지금은 화면에서 그 장수를 볼 수 없다. 화면은 `pg-listpages-1`이 만들고 있으며, 출시 전에 함께 합쳐져야 한다.
