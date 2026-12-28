# 업그레이드 대조와 복귀 병합 점검

공동 작업본 `65a1a72b9`에 `04c83bb75`를 합친 커밋은 `1516f1602773ff106c601a57484ca16a1dd49595`이다. 업그레이드 전후 판정 대조와 승인, 이전 코드와 데이터로 함께 돌아가는 절차, 판정별 사본의 위치와 보관 기한을 반영했다.

## 결과

- 두 번째 공동 작업본 `4f4f6b0d7`까지 합쳤다. 마지막 코드 `d761c8aa9`에서 mvr 백엔드 386건 통과, 예상 실패 13건과 mvg pytest 52242215475의 1,135건 통과를 확인했다. 실패와 건너뜀은 0건이다. 전체 백엔드 시험은 공동 작업본에서 별도로 실행한다.
- 같은 코드에서 mvr 웹 단위 시험은 2,943건이 통과했다. mvr 브라우저 시험은 494건 통과, 29건 건너뜀이다. mvg assistant 52240328729는 46건이 모두 통과했다.
- 예전에 합격으로 기록한 사진 41,717건 중 15,452건은 재검으로 옮기고 26,265건은 유지한다. 장부만 봤을 때보다 검사 기록에서 새로 유지 대상이 된 120건 중 70건을 다시 보류했다. 확인 대기 66건과 기록 불일치 4건이다. 나머지 50건은 두 번째 확인을 끈 상태에서 조정을 마친 경우였다.
- 마지막 두 작업본 사이에는 복귀 시 예전 장부를 읽는 코드와 그 시험만 달라졌다. 라인 연동은 바로 앞 작업본에서 mvg line 52235051985로 1,158건 통과, 74건 건너뜀을 확인했다.

## 결정을 내린 곳

- 운영 현황은 공동 작업본의 발견 번호로 확인 내용을 기록한다. 같은 사진의 실시간 검사 사본과 판정별 사본도 각각 구분한다.
- 다른 파일이 같은 이름을 쓰면 합격 사본을 겹치지 않는 이름으로 옮기고 두 이름을 알린다. 준비 폴더에 계획에 없는 파일이 남으면 폴더를 알린다.
- 원래 출력 폴더가 끊기면 다른 폴더에서 발견한 파일에만 확인을 기록할 수 있다. 원래 사본을 꺼낼 의무와 화면의 대기 표시는 계속 남는다.
- R204에 따라 등록 표시와 폴더 번호가 맞는 원래 합격 폴더에서는 판정이 바뀐 사본과 같은 이름의 파일도 덮어쓰지 않고 꺼내 알린다. 다른 검사의 사본은 해당 판정을 따른다. 폴더가 다르거나 사본을 쓴 기록이 없으면 이름만으로 옮기지 않는다. 합격 폴더에 넣을 때는 사본 기록과 파일을 대조하고 판정의 근거를 다시 확인한다. 시작 때 합격 파일을 하나씩 열지 않는다.
- 출력 폴더에 만든 사본은 공동 작업본의 쓰기 순서를 지킨다. 서비스가 멈춘 상태에서 옮긴 사본은 복귀 도구가 별도로 기록한다.
- 사본 목록과 대기열을 먼저 반영하고 검사 영수증에 기록한다. 이전 버전이 남긴 두 대기열과 폴더가 없는 영수증도 읽는다.
- 합격 폴더로 들어가던 사본과 철회를 마치지 못한 발견도 복귀 대조에 포함한다. 같은 파일이 중복되면 한 번만 센다.
- 프로젝트 설정과 기록의 분류에 새 키를 추가했다. `v2/smallest-defect.sqlite`는 다시 만들 수 있다.
- 두 번째 확인 절차와 담당 화면은 공동 작업본의 동작을 유지했다. 충돌한 검사 코드와 `test_one_verdict_at_every_exit.py`에서는 공동 작업본의 두 사람 확인 절차를 따랐다. 복귀는 판정을 읽으며 이력을 고치지 않는다.
- S161 a와 b의 설치기와 잠금 파일은 조정자의 결정으로 fx-deploy-1에서 다룬다. 설치 실패로 실행 환경까지 손상됐을 때의 복귀는 기존 `test_a_step_that_fails_after_the_switch_returns_code_and_data[install fails and damages the runtime]`에서 확인한다.

### 복귀와 보관 기한

- `deploy/rollback`과 `backend/team_rollback.py`는 `deploy/upgrade`의 복귀 절차로 대체했다. 이전 도구에서 다루던 라인 키 폐기, 프로젝트 권한 회수, 운영 모델 지정 해제, 합격 기준 변경을 되돌리는 경우의 시험도 새 도구로 옮겼다. 개발 서버에서 네 경우가 모두 통과했다.
- 전환 후 설치 실패와 관리자가 요청한 복귀는 `upgrade_return.put_back`에서 마친다. 돌아갈 때 사라지는 사람의 불합격 판정을 먼저 알린다. 복귀와 복원의 공통 처리 중 복원 기준 시각과 판정 보류, 번호 관리 등은 fx-deploy-1이 이어서 맡는다.
- R269에서 폴더 이름이 없는 예전 영수증과, 목록에서 판정이 비었거나 대기열에서 위치가 바뀐 사본도 확인한다. 실제로 확인한 사본과 있을 수 있는 사본을 구분하고, 다시 시작하고 나서 대조를 마치기까지 걸릴 수 있는 시간도 안내한다.
- 보관 기한을 확인하다 멈춰 임시 이름이 붙은 파일은 원래 폴더가 끊겨도 기록을 남기고 집계한다. 폴더가 돌아오면 이름을 되찾는다. 점으로 시작하는 불량 이름표의 사본도 같은 조건으로 정리한다.
- 예약 백업을 만들기 전에 공간을 확보할 때도 마지막 성공 기록이 가리키는 업그레이드 전 백업은 보존한다. 시계를 되돌렸을 때도 같다. 저장한 보관 기한이 없고 서비스 환경에만 값이 있어도 복원과 복귀 뒤 화면에서 다시 저장하기 전에는 사본을 지우지 않는다.
- 관리자 설명서에 기록과 위치, 크기, 수정 시각, 파일 번호, 소유자, 내용이 모두 같은 파일을 구별할 수 없다고 썼다. 권한 변경만으로도 달라지는 파일 상태 변경 시각은 대조하지 않는다. 배포 설명서에 새 버전의 백업에서 이전 버전으로 복귀할 수 없다는 점과 별도 백업 디스크에 필요한 공간을 적었다.
- R398에서 `reviewCapacity`, `unnumberedParts`, `smallestDefectPixels`, `partCheckAllowed`는 설정으로 대조한다. `labelRevision`, `criterionEvents`, `reviewCapacityAt`, `restoreConfirmations`, `evaluationSheets`, `labelRequests`, `labelRenames`, `missedAgreements`, `modelFiles`는 기록으로 분류했다. 복원할 때 `_rebind_training_version_aliases`에 `keep`과 `final_target`을 함께 준다.

## 과거 판정 자료

개발 서버에서 버전별 자료에 적힌 각 형태의 건수를 반영했다. 전체 105,508건 중 사진 검사에서 합격으로 기록된 41,717건을 대상으로 사유를 순서대로 한 번씩만 셌다.

| 복귀 시 처리 | 건수 |
|---|---:|
| 합격 유지 | 26,265 |
| 두 번째 확인 미완료 | 10,911 |
| 의견 불일치 | 366 |
| 다른 기록의 판정을 되풀이함 | 207 |
| 불량 의견이 남음 | 3,815 |
| 읽을 수 없어 보류 | 153 |
| 합격 철회 합계 | 15,452 |

다섯 번째 사유는 사진이면 검사 이력과 확인 답변을 함께 읽고 라인 기록이면 장부의 행을 읽는다. 복귀 도구가 불량 동의를 따로 추정하던 코드는 뺐다. 검사에 불량 의견이 남지 않아도 공통 판독기가 장부의 판정을 보류하면 사본을 꺼낸다. 위 표는 복귀 때의 판정 사유를 집계한 결과다. 모델을 다시 실행하거나 모든 사진의 상태를 실시간 서비스에서 재검사한 수치는 아니다.

### 장부만 읽은 경우와의 차이

기존 판독기 `06dc5a791`로 합격 유지 26,296건을 재현했다. 이전에 새로 꺼냈던 6건은 12월 17일판과 18일판에서 각각 3건이다. 모두 불량 판정에 동의한 뒤 첫 판정자가 취소한 기록으로, 지금도 불량 의견이 남아 철회한다. 첫 불량 판정에 두 번째 사람이 동의하고 첫 사람이 합격으로 바꾼 경우는 확인을 끄더라도 14개 버전의 84건을 모두 보류한다.

공동 작업본에서 장부의 불량 의견만 물으면 26,394건을 유지했다. 사진 검사 이력을 물으면 이 중 48건이 빠지고 120건이 더해져 26,466건이 됐다. 빠진 48건은 전부 불량 의견이 남았다. 12월 19일판과 21일판에서 각각 이어받은 합격을 되돌린 경우가 16건, 이어받은 불합격을 되돌린 경우가 8건이다. 이어받은 판정에 대한 이견 뒤에 합격을 말한 사람이 한 명뿐이었다.

더해진 120건은 아래와 같이 확인했다. 표의 번호는 각 자료에서 0부터 센 대표 기록 번호다. 각 기록을 실제 검사와 장부에 함께 넣었다. 검사 사진 목록의 최종 판정, 감시 사본과 판정별 사본의 폴더를 확인했다. 세 곳의 결과가 모두 같았다.

| 자료 | 번호 | 내용 | 건수 | 세 곳의 결과와 복귀 처리 |
|---|---:|---|---:|---|
| 12월 22일 photo-acts | 388 | 이어받은 불합격 반납 후 합격, 반납 사유 없음 | 4 | 재검, 기록 불일치 |
| 12월 22일 settlement | 43 | 불합격, 두 번째 사람 합격, 관리자 조정 | 18 | 재검, 두 번째 확인 대기 |
| 같은 버전 | 47 | 합격, 이견, 첫 사람 합격, 관리자 조정 | 12 | 재검, 두 번째 확인 대기 |
| 같은 버전 | 53 | 불합격, 두 번째 사람 합격, 조정 취소 후 다시 조정 | 12 | 재검, 두 번째 확인 대기 |
| 같은 버전 | 55 | 합격, 불합격, 첫 사람 합격, 관리자 조정 | 12 | 재검, 두 번째 확인 대기 |
| 같은 버전 | 59 | 불합격, 두 번째 사람 취소, 세 번째 사람 합격, 관리자 조정 | 12 | 재검, 두 번째 확인 대기 |
| 같은 버전 | 113 | 43번과 같은 순서, 확인 끔 | 15 | 합격 유지 |
| 같은 버전 | 122 | 53번과 같은 순서, 확인 끔 | 9 | 합격 유지 |
| 같은 버전 | 124 | 55번과 같은 순서, 확인 끔 | 9 | 합격 유지 |
| 같은 버전 | 127 | 59번과 같은 순서, 확인 끔 | 9 | 합격 유지 |
| 같은 버전 | 355 | 이어받은 합격, 두 번째 사람 합격, 원판정 취소 후 다시 합격, 확인 끔 | 8 | 합격 유지 |

120건 중 70건은 재검으로 옮기고 50건만 유지한다. 장부와 검사가 모두 불량 의견이 없다고 답한 경우에도 장부를 연결할 수 없는 72건은 재검으로 옮긴다. 12월 19일판과 21일판에서 합격을 두 번 말하고 취소한 기록이 각각 24건, 22일 photo-acts에서 반납 사유가 없는 기록이 24건이다.
첫 사람이 판정을 취소하고 두 번째 사람이 동의한 59건도 합격 폴더에서 꺼낸다. 12월 3일, 5일, 9일, 11일판 각 12건과 13일판 11건이다. 첫 판정은 사라졌지만 원판정에 연결할 수 없는 동의가 남아 있다. 최종 유지 수는 26,466건에서 70건과 72건, 59건을 뺀 26,265건이다.

이미 철회 대상인 기록에서 두 번째 확인이 끝나지 않았고 이전 답변도 남아 있다면 더 구체적인 사유로 안내한다. 유효한 불량 의견이 있는 342건과 확인할 수 없는 18건이 여기에 해당한다. 철회 합계에는 중복해 넣지 않았다.

### R228과 R239

다음 다섯 사례는 조정자의 결정에 따라 불량 의견(`defect`)에서 확인할 수 없음(`unclear`)으로 사유를 바꿨다. 모두 두 번째 확인을 켜거나 꺼도 사본이 합격 폴더를 떠나 재검으로 가며, 복귀 안내와 기록에 사유와 수가 남아야 한다.

1. 판정값과 예전 양식의 일부 항목이 없는 동의 뒤에 첫 사람이 불합격을 취소했다.
2. 1번과 같은 기록에서 두 번째 확인을 껐다.
3. 같은 양식으로 동의한 뒤 첫 사람이 불합격을 합격으로 바꿨다.
4. 불합격 판정 번호 대신 취소 번호에 판정값 없이 동의했다.
5. 취소 번호에 불합격 판정값과 함께 동의했다.

읽을 수 없는 답변 뒤에 합격을 말한 사람이 한 명이면 계속 보류하고, 두 사람이 이후에 합격을 말하면 해제한다. 12월 17일과 18일에 실제로 쓴 온전한 동의는 판정값이 없어도 원래 판정 번호에 연결되어 불량 의견으로 남는다. 이 두 가지를 구분하는 공통 판독기 `opinions`와 `review_claims`는 변경하지 않았다.

## 병합 직후의 점검

- 공통 조상은 `81e258836`이다. `lost-lines.py` 양방향에서 공동 작업본 17개 파일 123줄과 기능 브랜치 10개 파일 529줄이 달라졌다.
- 쓰기 예약과 이동 기록은 공동 작업본의 방식에 파일 번호 및 소유 확인을 더했다. 사본의 보호와 충돌 처리는 덮어쓰기 없는 이동으로 바꿨다. 예전 단독 알림과 확인 경로는 번호가 있는 발견 기록에 합쳤다.
- 설정과 운영 알림은 두 쪽의 사유를 함께 다룬다. 백업과 배포 명령은 새 버전이 제공하는 도구와 되돌리는 절차를 쓴다. 관리자 화면, 가짜 응답, 설명서는 현재 카드와 단추 이름에 맞췄다.
- `doubled-names.py`가 비교한 파이썬 파일은 67개다. `gone-texts.py`에서 사라진 문구 6개의 남은 사용처는 0곳이다.
- `count-marks.py`가 센 예상 실패 7개는 양쪽을 합치기 전과 같다. 기존 1개, 2개, 4개가 그대로 남았다. 건너뛰기 표시는 16개, 실행 중 건너뛰는 호출은 3개다. 추가된 표시는 리눅스 전용 파일 처리와 관리자 권한에서 재현할 수 없는 쓰기 거절 등을 위한 기존 시험의 조건이다.

## 화면

개발 서버에서 빌드한 웹 화면을 1366×768과 1920×1080으로 각각 찍어 원래 크기로 확인했다. 가상 응답은 관리 요약, 저장 공간, 운영 현황에 썼다.

- 관리 요약에서 좁은 쪽은 두 열, 넓은 쪽은 세 열로 보였다. 사본 1,260장 가운데 1,250장을 지우기 전에 확인을 기다린다는 안내와 사본 정리 확인 단추가 보였다.
- 저장 공간의 전체 용량, 남은 용량, 사용률과 프로젝트별 수치가 열 안에 맞았다. 삭제를 보류한 사본 수와 서버 날짜를 대조할 수 있었고, 확인란을 고르기 전에는 지우기 단추가 비활성이었다. 점검 중 멈춰 임시 이름으로 남은 파일은 원래 위치를 함께 표시했다.
- 백업의 마지막 성공, 다음 예약, 최근 백업과 함께 성공 기록이 없는 파일과 읽지 못하는 파일을 각각 다른 경고로 표시했다. 좁은 쪽에서는 최근 백업 표를 보려면 아래로 내려야 했다.
- 업그레이드 대조에서 120장 가운데 새 합격 1장과 합격에서 재검 또는 불합격으로 바뀐 2장이 나왔다. 전환을 막은 사진과 승인 단추가 보였다. 새 합격이 0장인 경우에는 정상 전환과 되돌리기용 사본의 보관 기한이 나왔다. 좁은 화면에서 표 머리글 일부가 두 줄로 나뉘었고 수치가 겹치지 않았다.
- 운영 현황에서 합격 사본을 옮기지 못한 항목과 다른 이름으로 옮긴 항목, 직접 확인할 준비 폴더가 따로 나왔다. 원래 폴더가 연결되지 않은 항목에는 확인 단추가 없었다. 좁은 쪽은 긴 안내 목록 안을 내려서 읽었다.

- 팀 서버에서는 설치 버전과 위치, 마지막 백업, 작업본에 변경된 파일이 1개라는 주의와 사전 점검 단추를 확인했다. 좁은 화면에서는 두 번째 명령까지 보였고 아래로 내리면 세 번째 명령도 읽을 수 있었다. 넓은 화면에서는 세 명령이 함께 보였다. 대조 이력이 없는 경우, 운영 모델과 출력 폴더가 없는 경우도 확인했다.
- 예약 백업이 없고 같은 디스크를 쓰는 상태의 경고가 보였다. 두 화면 모두 긴 예약 명령을 끝까지 보려면 가로로 움직여야 했다. 옆에 복사 단추가 있었다. 수동 백업 성공 1건도 확인했다.
- 읽지 못한 자료가 있으면 120장 대조와 제외 12장을 따로 표시했다. 사본 확인 양식은 두 화면 모두 기록과 취소 단추가 보였고 옆의 ‘지금 할 일’도 읽을 수 있었다.

- 마지막 병합 뒤 가상 응답에 사본 확인과 CPU 전환을 함께 넣었다. 운영 현황에 각각 한 항목씩 나왔다. 넓은 쪽은 두 안내가 한 번에 보였다. 좁은 쪽은 목록 안을 내리니 CPU로 전환한 시각과 까닭이 보였고 ‘지금 할 일’도 읽을 수 있었다.

## 시험 도중 발견한 차이

- mvr 공동 작업본에서 대조한 사본 관련 시험 36건이 통과했다. 기능 브랜치에서 먼저 대조한 사본 시험은 185건 통과했다. 그림 파일의 공개 이름이 사라지는 순간과 이동 기록을 적는 순서가 달라졌다. 기존 시험이 기다리던 함수를 실제로 이동하는 함수로 바꾸고, 대조 중인 사본은 임시 이름과 원본 사진의 내용까지 확인했다.
- mvg 52194865907에서 웹 타입 검사와 빌드가 실패했고 린트는 통과했다. 실패한 단위 시험은 아래 세 가지다. 양쪽 원본의 해당 단위 시험은 mvr에서 각 20건 통과했다. 수정 후 mvr 4개 파일 30건과 mvg 52200294812의 타입 검사, 린트, 단위 시험, 빌드가 통과했다.
  - src/manualPhrases.test.ts > 설명서에 인용한 화면 문구 > 모두 제품 문구(messages*.ts)에 있다
  - src/messages.line.test.ts > 웹훅 시도의 종류를 메일과 같은 이름으로 표시하고 시험과 결정을 구분한다
  - src/screens/operation/inputAlerts.test.ts > 확인을 기다리는 사본 정리와 쓰지 못한 사본을 출력 폴더와 장수로 알린다
- mvg browser 52199905436에서 관리자 설정, 서버 관리, 운영 현황의 기존 시험 30건이 통과했다. mvr에서 화면을 따로 찍는 시험은 첫 빌드가 중단됐다. 다음 실행에서는 단일 사용자 화면으로 팀 서버 전용 페이지를 열어 `capture 1366`과 `capture 1920` 두 건이 실패했다. 저장 공간의 대조 카드로 경로를 바로잡고 두 건 모두 통과했다.
- mvr 과거 판정 자료 첫 실행에서 4건 통과, 1건 실패했다. 새 시험이 자료 한 줄에 들어 있는 건수만큼 세지 않았다. 독립 집계 1건과 수정 후 재실행 1건이 통과했다.
- mvr 사본 첫 실행에서 292건 통과, 166건 실패했다. 재실행에서는 앱 정리 플러그인을 끄고 173건 통과, 18건 실패했다. 두 실행 사이에 코드를 고쳤다.
- mvg pytest 52195410528에서 1,459건 통과, 35건 실패, 준비 중 오류 37건, 예상 실패 3건, 건너뜀 3건이었다. 합성 모델이 이미 있는 설치를 만드는 과정에서 학습 환경이 없어 프로젝트 만들기가 거절됐다. 그 시험 자료를 만드는 동안에만 학습 환경이 있다고 답한다. 라인 사진의 파일 경로와 이전 버전의 사진 저장 표는 공통 판독 함수를 거치도록 고쳤다.
- mvr 기능 브랜치의 나머지 대조에서 44건 통과, 2건 실패했다. 원본을 압축 해제할 때 배포용 버전 정보가 들어가서 시험 설치보다 옛날 버전으로 읽혔다. 같은 커밋의 체크아웃용 `deploy/RELEASE`로 두 건을 다시 실행해 모두 통과했다.
- mvg pytest 52200843863에서 747건 통과, 49건 실패, 예상 실패 5건이었다. mvr에서 공동 작업본의 49건과 기능 브랜치에 있는 2건이 통과했다. 합격 폴더에 다른 파일이 들어왔을 때의 철회 규칙, 복사 중 중단된 위치, 사본을 공개할 때 잠그는 범위와 배포 도구에 필요한 버전 정보를 바로잡았다.
- mvg pytest 52204569190에서 한 프로세스로 사본 공개 시험을 다시 실행해 23건 통과, 1건 실패했다. `backend/tests/test_pass_copy_publications_2026_12_22.py::test_an_error_before_the_rename_took_effect_leaves_nothing_behind`에서 디스크가 가득 차면 검사가 멈출 때까지 기다리던 부분이다. 공간이 생길 때까지 기다렸다가 사본 한 장을 쓰는 경우와 쓰기 오류로 멈춰 사람이 다시 시작하는 경우를 각각 검증한다.
- mvg pytest 52202992935에서 294건 통과, 19건 실패, 예상 실패 1건이었다. 시험 시계를 보관 기한보다 많이 앞당긴 경우에 관리자 확인 전에는 사본이 남고 확인한 뒤에는 옮긴 사본만 지워지는지 검증한다. 판독 시험에는 모델이 사용하는 엔진과 입력 크기, 클래스 이름을 추가했다.
- mvg pytest 52205062229에서 판독, 보관 기한과 복귀 시험 53건이 모두 통과했다. 설치 실패 뒤 이전 코드와 데이터로 돌아가는 경우도 포함했다.
- R398은 mvr에서 별도 확인했다. 다른 브랜치의 점검 파일은 없어진 `team_rollback`을 불러와 수집 오류 1건이 났다. L4a는 현재 도구로 7일 설정을 보존하고 자동 삭제를 끈 다음 `upgrade_return.losses`에서 두 값을 확인했다. L4b는 일곱 키의 대조를 그대로 확인했다. 두 건 모두 통과했다.
- mvr에서 폴더 연결이 끊겼을 때와 같은 이름의 파일이 생겼을 때의 시험 7건이 통과했다.
- mvg pytest 52206180744에서 800건 통과, 9건 실패, 예상 실패 5건이었다. mvr에서 공동 작업본의 해당 시험은 매개변수 전체 13건이 통과했다. 기능 브랜치에는 해당 시험이 없었다. 6건은 이름 충돌 확인 조건을 다른 시험에 넣어 생긴 실패였다. 나머지 3건은 파일 번호와 기록에 남긴 위치를 함께 출력하는 임시 시험으로도 실패했다. 사본이 다른 이름으로 옮겨진 뒤 기록이 원래 이름에 남거나 같은 이름의 다른 파일에 붙었다. 사본을 보낸 기록을 파일 번호에 맞춰 옮기고 철회한 합격 폴더의 번호를 사본 목록의 `passInside`에 남겼다. 같은 폴더에서 같은 이름의 다른 파일이 두 번째로 발견되면 따로 알리고, 폴더 자체가 바뀌었다면 그 파일을 그대로 둔다. 임시 시험 3건과 별도 확인 12건이 통과했다.
- mvg pytest 52210040954에서 앞서 실패한 세 파일 전체를 실행해 125건이 모두 통과했다.

## 같은 사진의 라인 불합격과 합격 사본

R334는 사진에 대한 판정을 저장할 때 이미 사용하던 같은 사진의 대조를 라인 기록에도 적용했다. 라인 판정이 바뀌면 같은 사진의 사본만 색인으로 찾아 합격 철회를 판정과 함께 기록한다. 판정을 저장한 뒤 폴더에 접근하므로 지연된 정기 대조를 기다리지 않는다. 본래의 사진 판정과 마찬가지로 폴더가 끊겼다면 대기열에서 재시도한다.

- mvr 공동 작업본과 병합 중인 작업본에서 등록된 감시 사본과 판정별 사본이 모두 남는 현상을 각 1건 재현했다. 정기 대조가 한 시간 뒤로 잡혀 있어도 두 사본을 재검으로 옮기고 두 파일에 원래 사진이 있는지 확인하는 시험을 추가했다. 수정 후 1건이 통과했다. 기능 브랜치에는 이 시험에 쓰는 폴더와 라인 시험 자료가 없다.
- mvr 팀 서버 임시 시험에서 처음에는 데이터 폴더 아래에 공유 폴더를 만들어 등록이 거절됐다. 별도 공유 폴더를 등록하고 공개 복사 경로를 호출한 시험은 공동 작업본과 병합 중인 작업본에서 각 1건 실패했다. 수정 커밋 작성과 동시에 전송을 시작한 실행도 1건 실패했다. 전송을 다시 하고 저장한 판정과 대기열을 함께 보니 재검으로 이동해 1건 통과했다. 앱 정리 플러그인을 끄고 다시 실행한 같은 시험도 1건 통과했다.
- 별도 검토 브랜치 `fee5a92f0`의 7번 시험 원문은 등록하지 않은 임시 폴더를 `opened=None`으로 직접 넘긴다. mvr에서 수정 전후 예상 실패 각 1건, 수정 후 예상 실패 표시를 무시하고 실행해 실패 1건이다. 이동 시 폴더를 찾지 못해 `not_found`가 남았다. 등록되지 않은 경로를 열지 않는 규칙을 지켰다. 이 검토 파일은 이번 병합 대상에 없고 제품 경로는 앞의 등록한 폴더로 확인했다.

## 과거 판정과 공동 작업본의 대조

- mvr에서 `4d28da593`의 개발 서버 전용 13개 파일과 `test_return_waiting_pass_2026_12_24.py`를 실행했다. 235건 통과, 5건 실패, 예상 실패 13건이었다. 실패 5건은 모두 예전 불량 동의를 읽는 시험에서 나왔다. 기능 브랜치의 같은 시험은 매개변수 전체 8건이 통과했다. 공동 작업본에는 해당 복귀 시험이 없다. 그 판독기만 같은 자료로 따로 확인한 시험 1건에서 동의 답변의 생략된 필드와 취소 번호에 달린 답변이 원래 판정과 연결되지 않는 것을 확인했다.

- mvr에서 앱 정리 플러그인을 끄고 불량 동의 시험만 다시 실행해 3건 통과, 같은 5건 실패였다. 과거 판정 자료의 동의가 저장된 모양을 확인한 시험은 1건 통과했다.
- mvr에서 두 판독기의 결과를 비교한 시험 3건과 검사 판정 확인 1건이 통과했다. 대표 기록을 제품 경로에서 확인하려고 만든 임시 시험은 처음에 표 하나를 빠뜨려 1건, 사본 이름이 달라 1건 실패했다. 자료를 맞춰 7건 통과 후 장부와 사진을 한 번에 저장하도록 준비 과정을 바로잡아 11건 통과했다. 표의 11개 예는 정식 시험에도 추가했다.
- mvr에서 장부의 보류 여부, 확인 대기와 겹친 사유, 취소 뒤 답변, 최종 판정 수를 따로 집계한 시험은 각각 1건 통과했다. 중간에 비어 있는 임시 시험 파일이 전송된 실행은 0건이다.
- mvr에서 앱 정리 플러그인을 끄고 R239 변경을 확인했을 때 83건 통과, 3건 실패했다. 세 건 모두 재검으로 옮겼지만 안내 사유가 달랐다. 이전 판정에 대한 답변 시험은 기능 브랜치에서 4건이 통과했다. 공동 작업본에는 이 파일이 없다. 확인을 켜고 첫 사람이 다시 합격으로 바꾼 시험은 이번에 추가했다. 답변 자체가 온전하지 않은 두 가지와 온전한 답변 뒤 다시 판정한 두 가지를 나누고, 유효한 불량 의견을 확인 대기보다 먼저 알렸다.

- mvr에서 사유를 바로잡고 37건이 통과했다. `cb629c5ca`의 개발 서버 전용 13개 파일과 복귀의 확인 대기 시험은 251건 통과, 예상 실패 13건이었다. 웹 단위 시험은 323개 파일 2,939건 통과했다. 타입 검사, 린트, 빌드와 세 생성기의 검사도 통과했다.
- mvg pytest 52211179769에서 `4d28da593`의 관련 파일 570개를 실행했다. 15,889건 통과, 11건 실패, 준비 오류 0건, 예상 실패 142건, 건너뜀 78건이었다. `test_one_verdict_at_every_exit.py`도 이때 파일 전체를 한 번 실행했다. 5건은 위 R228/R239의 불완전한 답변이었다. 다른 6건은 공동 작업본 `65a1a72b9`와 `4f4f6b0d7`에서 각각 mvr로 모두 통과했다. 기능 브랜치에 있는 것은 서비스 격리 시험뿐이며 mvr에서 1건 통과했다.
- 그중 서비스 격리 시험은 호스팅 환경의 임시 폴더 위치에 따라 결과가 달라진다. [앞서 확인한 원인](hosted-only-failures-2026-12-24.md)의 두 번째 사례와 같다. 개발 서버에서는 원본과 병합본 모두 통과했지만 홈 폴더 쓰기 제한 문제 자체는 남아 있다. 설치기와 격리 설정은 변경하지 않았다.

## 이동한 공동 작업본과의 병합

`cb629c5ca`에 지정된 `4f4f6b0d7`을 병합한 커밋은 `4e5f6d0ae`이다. 다섯 파일에서 충돌했다. 알림 종류, 알림 본문, 운영 현황을 합치고 두 타입 파일과 도우미 적용 범위는 개발 서버에서 다시 생성했다.

- CPU로 전환한 시각과 사유, 백업을 읽을 수 없는 경우, 사본 정리 확인과 사본 저장 대기를 모두 알린다. 한 감시 입력을 읽지 못하면 메일과 웹훅 둘 다 그 입력의 중지 이력과 사본 저장 대기 이력을 유지한다. 단순한 요약에는 감시 입력 목록이 없을 수 있다.
- 중지된 프로젝트 이름을 볼 수 없는 사람에게는 그 사본 알림도 보내지 않는다. 이름이 보이는 경우 오늘 요약에 한 번 센다. 같은 오류를 24시간마다 다시 기록할 때 최초 시각을 유지한다. 운영 현황의 한 목록에 사본과 판정 장치 변경이 한 항목씩 있다.
- R422에서 새로 생긴 불량 이름표를 반영하려고 모델 지정 미리 보기를 사용한다. 이 경로는 `projected_criterion`에서 `operating_criterion`과 `model_criterion`을 거친다. 복사할 때의 합격 중단 사유도 공동 작업본의 `held_reason`으로 읽는다. 병합한 기능에서 프로젝트의 합격 여부를 `designation.pass_criterion`만으로 묻는 곳은 없다. 과거 장부의 정책을 읽는 `stored_values.pass_criterion`은 그대로 둔다.
- R398에서 추가로 분류할 프로젝트 저장 키, 표, 저장 파일은 없었다. `photoLabels`는 사진 수에서 읽을 때마다 구하므로 설정과 기록 어디에도 저장하지 않는다고 시험한다. 바뀐 `meta_revision`은 이전 버전에서도 열린다. 두 원본 모두 트리거 이름으로 유무를 확인한다. 새 형식에서 두 이전 버전으로 각각 열고 수정하여 개정 번호가 12에서 13으로 바뀌고 파생 값은 저장되지 않는 것을 확인했다.
- 학습 종료 처리는 작업자가 맡는다. 대조할 모델은 프로젝트의 운영 모델 번호로 정하고, 없어진 작업은 상태와 관계없이 작업 번호로 대조한다. 등록 중인 후보가 실행 중일 때와 완료된 뒤에 같은 두 사진과 운영 모델을 대조했다. 두 번 모두 빠진 판정은 없었다. 작업 행을 지운 뒤에만 누락 1건이었다.
- R204와 R265에서 원래 폴더 번호와 등록 기록이 없고 내용도 달라진 파일은 이름만으로 옮기지 않는다. 감시와 판정별 복사 모두 5개 중 원본과 같은 4개만 재검으로 옮긴다. 다른 1개의 파일 번호와 내용은 그대로이고 두 번 시작해도 확인 대기가 남는다고 시험한다. 원래 폴더가 확인되면 다른 파일도 합격에서 꺼내 알리는 시험도 유지했다.
- 사본을 공개한 뒤 보관 기록을 쓰기 전에 옮기면, 기록이 합격 위치에 남아 기한이 지나도 재검 사본을 지우지 못했다. 먼저 예약된 공개 기록 다음에 이동을 기록한다. 파일 번호, 크기와 수정 시각이 맞아야 한다. 그 사이 다른 파일이 이름을 차지하면 내용이 같아도 자동 삭제할 사본으로 등록하지 않는다.

### 추가 병합 중의 시험

- mvr 첫 대조에서 1건 통과, 7건 실패했다. 사본과 알림 관련 5건은 mvg와 같았다. 나머지는 파생 값까지 저장 키로 세던 시험과 예전 판독기에 없는 함수를 호출한 임시 시험이었다. 저장 키 시험은 기능 브랜치에서 mvr 1건 통과했고 두 공동 작업본에는 없었다. 두 버전에서 사용하는 연결 함수로 수정한 임시 시험은 1건 통과했다.
- mvr 두 번째 대조에서 8건 통과, 1건 실패했다. 관리자가 사본 정리를 확인하는 경우도 점검했으나 기록이 옛 위치에 남은 문제가 있었다. 임시 확인 시험은 다른 시험의 매개변수 표시가 들어가서 수집 오류 1건, 이를 제거하고 위치 오류를 1건 재현했다. 이동 기록을 고쳐 mvr 9건이 모두 통과했다. 다른 파일로 바뀐 경우를 추가하고 서비스 격리 시험을 함께 실행해 5건 통과했다.

### 예전 장부에 판정 출처가 없을 때

mvg pytest 52223764301에서 `9b463bf57`의 관련 시험 114개 파일을 실행했다. 3,802건 통과, 27건 실패, 준비 오류 0건, 예상 실패 13건, 건너뜀 14건이었다. 실패는 모두 사본 복귀, 이전 데이터가 모르는 사본, 복귀로 사라지는 기록 시험에 있었다. 두 공동 작업본에는 이 세 파일이 없다. mvr에서 기능 브랜치의 같은 시험은 매개변수 전체 32건이 통과했다. 병합본에서 앱 정리 플러그인을 끄고 대표 시험을 다시 실행해 10건이 같은 이유로 실패했다.

이전 장부에서 사람의 판정 없이 모델만 합격이라고 한 경우, 판정 본문에 출처가 없으면 공통 판독기에 사진을 연결하지 못했다. R239에서 읽지 못한 답변을 보류하면서 이런 사본까지 한 장 더 재검으로 옮겼다. `d761c8aa9`에서 사본 목록의 검사 번호와 사진 번호가 장부의 행 번호와 정확히 일치하면 그 번호도 판독기에 함께 넘겼다. 사람의 판정이나 영역 확인 이력이 있으면 이렇게 보충하지 않는다. 다른 사진 번호가 적혀 있거나 그 사진에 연결되지 않는 답변이 남아 있으면 보류한다. 판독기를 실행할 수 없을 때도 남은 답변을 무시하지 않는지 함께 시험했다.

## 두 번째 병합 뒤의 확인

두 번째 병합 직후 `4e5f6d0ae`에서 mvg team 52221122176으로 14개 파일을 실행해 114건 통과, 1건 건너뜀, 실패 0건이었다. 이후 알림 이력을 보완한 `1ca23779f`, 학습 등록과 파생 값 시험을 추가한 `b25465217`, 사본과 다른 파일을 구별하는 시험을 보강한 `4486079d3`, 이동 기록을 바로잡은 `9b463bf57` 순서로 반영했다.

이 중 아래 표는 코드 `9b463bf5780c3f91daab1d497be6d5d4553dc55f`의 결과다. 같은 시험을 여러 번 실행한 경우 합산하지 않았다.

| 실행 | 범위 | 통과 | 실패 | 오류 | 예상 실패 | 건너뜀 |
|---|---|---:|---:|---:|---:|---:|
| mvr | 웹 단위 시험 324개 파일 | 2,943 | 0 | 0 | 0 | 0 |
| mvr | 개발 서버 전용 13개 파일과 복귀의 확인 대기, 서비스 격리 | 254 | 0 | 0 | 13 | 0 |
| mvr | 가상 응답을 쓰는 브라우저 시험 14개 파일 | 143 | 0 | 0 | 0 | 27 |
| mvr | 운영 현황 두 크기, 처음과 목록을 내린 뒤 | 4 | 0 | 0 | 0 | 0 |
| mvr | 실제 백엔드 브라우저 시험 27개 파일 | 228 | 0 | 0 | 0 | 1 |
| mvr | 백업에서 비밀 정보 제외, 폴더 승인, 과거 판정 대조 | 46 | 0 | 0 | 0 | 0 |
| mvr | 관리 화면 틀, 복사 폴더 보류, 판정별 복사 결과 | 9 | 0 | 0 | 0 | 0 |
| mvg line 52235051985 | 리눅스 라인 연동 전체 | 1,158 | 0 | 0 | 0 | 74 |

## 마지막 코드에서 다시 확인한 결과

`d761c8aa9ce55056f2564aba94da2d7527e5d167`에서는 복귀 때 예전 장부를 읽는 부분과 그 시험만 더 바꿨다. 이 작업본에서 복귀 당시의 판정 자료 전체를 다시 세었고 위의 합격 유지 26,265건과 철회 15,452건이 그대로였다.

| 실행 | 범위 | 통과 | 실패 | 오류 | 예상 실패 | 건너뜀 |
|---|---|---:|---:|---:|---:|---:|
| mvr | 복귀 관련 5개 파일 전체, 앞서 실패한 27건 포함 | 132 | 0 | 0 | 0 | 0 |
| mvr | 개발 서버 전용 13개 파일과 복귀의 확인 대기, 서비스 격리 | 254 | 0 | 0 | 13 | 0 |
| mvr | 웹 단위 시험 324개 파일 | 2,943 | 0 | 0 | 0 | 0 |
| mvg assistant 52240328729 | 팀 서버에서 도우미 화면 전체 | 46 | 0 | 0 | 0 | 0 |
| mvr | 실제 백엔드 브라우저 시험 27개 파일 | 228 | 0 | 0 | 0 | 1 |
| mvr | 가상 응답 브라우저 시험 17개 파일 | 152 | 0 | 0 | 0 | 27 |
| mvr | 팀 서버 브라우저 시험 14개 파일 | 114 | 0 | 0 | 0 | 1 |
| mvg pytest 52242215475 | 알림과 읽지 못한 기록, 사본과 설치, 복귀 등 24개 파일 | 1,135 | 0 | 0 | 0 | 0 |

mvr에서 웹 타입 검사, 린트, 빌드와 `generate_api_types.py`, `generate_web_api_types.py`, `generate_assistant_coverage.py`의 `--check`가 모두 통과했다. 빌드는 압축 전 500 kB가 넘는 묶음이 있다는 경고를 냈다. 개발 서버 전용 시험의 예상 실패 13건 가운데 10건은 여섯 번째 교차 점검, 나머지는 이름표 변경과 라인 응답 관련 시험이다. 사본 삭제 재점검 두 파일과 복귀의 두 번째 확인 대기 시험에는 예상 실패가 없었다.

실제 백엔드 브라우저 시험에서 건너뛴 1건은 원본 파일을 직접 올리는 승인 시험이다. 따로 모델 파일을 받지 않았다. 팀 서버에서는 문자 읽기 모델이 필요해 초안 저장 시험 1건을 건너뛰었다. 가상 응답 시험의 27건은 설명서용 화면을 별도로 찍을 때만 실행한다. 이번에 바뀐 화면은 앞에서 설명한 대로 두 크기에서 따로 찍어 확인했다.

개발 서버에서 시작한 시험과 브라우저용 서비스는 모두 끝났다. 이 작업본과 임시 폴더를 작업 경로로 쓰는 프로세스를 조회해 남은 것이 0개임을 확인했다. 따로 종료할 프로세스는 없었다. `mvr --drop`으로 작업본과 임시 폴더를 정리했다. 화면 사진은 저장소에 넣지 않았다.

## 남은 일

- 백엔드 전체 시험은 이 작업본에서 실행하지 않았다. 조정자가 합친 작업본에서 한 번 실행한다. 앞의 570개 파일과 마지막에 다시 확인한 파일은 아래에 나눠 적었다.
- S161 a와 b, 복귀를 복원으로 처리하는 나머지 절차는 fx-deploy-1에 남았다. 복귀할 때 지워지는 판정에 대한 안내를 확인하고 되돌려야 한다.
- 호스팅 환경의 서비스 격리 시험과 등록되지 않은 경로를 쓴 별도 검토 시험은 위에 적은 조건에서 결과가 다르다. 두 경우 모두 제품에서 허용하는 경로를 바꾸지 않았다.

## 실행한 파일

<details>
<summary>마지막 mvg pytest (24개)</summary>

```text
backend/tests/test_acceptance_rollback_2026_12_22.py
backend/tests/test_alert_mail.py
backend/tests/test_carried_decisions.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_notices_are_told_2026_12_25.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_held_2026_12_28.py
backend/tests/test_field_tally_2026_12_24.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_operations_stage2.py
backend/tests/test_python_compatibility.py
backend/tests/test_queue_in_parts_2026_12_25.py
backend/tests/test_rollback_set_aside_2026_12_22.py
backend/tests/test_service_text_encoding.py
backend/tests/test_shared_web_review.py
backend/tests/test_unread_notices_2026_12_23.py
backend/tests/test_upgrade_changes_2026_12_23.py
backend/tests/test_upgrade_comparison.py
backend/tests/test_upgrade_first_start_2026_12_23.py
backend/tests/test_upgrade_return_2026_12_22.py
backend/tests/test_upgrade_settings_2026_12_22.py
```

</details>

<details>
<summary>예전 장부의 사본과 과거 판정 재검사 (5개)</summary>

```text
backend/tests/test_return_copy_findings.py
backend/tests/test_return_copies_2026_12_24.py
backend/tests/test_return_unknown_copies_2026_12_25.py
backend/tests/test_upgrade_return_losses_2026_12_24.py
backend/tests/test_upgrade_opinions_corpus.py
```

</details>

<details>
<summary>mvg pytest 52223764301 (114개)</summary>

```text
backend/tests/test_acceptance_admission.py
backend/tests/test_acceptance_clock.py
backend/tests/test_acceptance_rollback_2026_12_22.py
backend/tests/test_alert_mail.py
backend/tests/test_api_v2_upload_controls.py
backend/tests/test_backup_proof_2026_12_24.py
backend/tests/test_backup_restore_review_2026_12_22.py
backend/tests/test_backup_retry_message.py
backend/tests/test_candidate_before_its_answer.py
backend/tests/test_carried_decisions.py
backend/tests/test_compare_readings.py
backend/tests/test_copy_folder_mark_2026_12_24.py
backend/tests/test_copy_folders_follow_2026_12_23.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_notices_are_told_2026_12_25.py
backend/tests/test_copy_receipts_2026_12_22.py
backend/tests/test_copy_removal_question_2026_12_24.py
backend/tests/test_copy_retention_2026_12_22.py
backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py
backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py
backend/tests/test_crosscheck_allowed_folders_round3_2026_12_22.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_crosscheck_held_2026_12_28.py
backend/tests/test_crosscheck_join_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py
backend/tests/test_crosscheck_join_recheck_3_2026_12_23.py
backend/tests/test_crosscheck_paths.py
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_damaged_results_pages_2026_12_25.py
backend/tests/test_day_one_calibration.py
backend/tests/test_decision_store_creation.py
backend/tests/test_deleted_reject_2026_12_23.py
backend/tests/test_edge_labels_2026_12_27.py
backend/tests/test_ended_basis_compares_at_once_2026_12_25.py
backend/tests/test_ended_copies_leave_first_2026_12_25.py
backend/tests/test_evaluation_sheets.py
backend/tests/test_every_shared_reason_ends_in_a_round_2026_12_25.py
backend/tests/test_field_tally_2026_12_24.py
backend/tests/test_first_opinion_reader_2026_12_23.py
backend/tests/test_installer_first_day.py
backend/tests/test_interrupted_copies_2026_12_23.py
backend/tests/test_isolated_worker_imports.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_join_copy_folders_2026_12_23.py
backend/tests/test_join_repaired_copies_2026_12_24.py
backend/tests/test_last_question_before_a_copy_2026_12_25.py
backend/tests/test_line_prerequisites_2026_12_22.py
backend/tests/test_line_resend_c5_c10_2026_12_22.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_manual_earlier_copies_2026_12_25.py
backend/tests/test_many_photos_are_compared_in_a_job_2026_12_25.py
backend/tests/test_model_fingerprint_2026_12_22.py
backend/tests/test_model_identity_after_a_move_2026_12_24.py
backend/tests/test_no_page_compares_photos_2026_12_25.py
backend/tests/test_no_project_waits_for_another_2026_12_25.py
backend/tests/test_normal_label_upgrade.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_ocr_family.py
backend/tests/test_one_project_stops_no_start_2026_12_23.py
backend/tests/test_operating_model.py
backend/tests/test_operations_stage2.py
backend/tests/test_pass_copy_place_2026_12_22.py
backend/tests/test_pass_copy_publications_2026_12_22.py
backend/tests/test_per_verdict_copy_files_2026_12_23.py
backend/tests/test_photo_catalogue_creation.py
backend/tests/test_python_compatibility.py
backend/tests/test_queue_in_parts_2026_12_25.py
backend/tests/test_quiet_ledger_2026_12_23.py
backend/tests/test_release_gate.py
backend/tests/test_released_folder_copies_2026_12_22.py
backend/tests/test_replaced_copy_2026_12_25.py
backend/tests/test_return_copies_2026_12_24.py
backend/tests/test_return_copy_findings.py
backend/tests/test_return_unknown_copies_2026_12_25.py
backend/tests/test_review_claude_allowed_folders_2026_12_22.py
backend/tests/test_review_claude_perf_2026_12_22.py
backend/tests/test_review_verdict_fixes_2026_12_18.py
backend/tests/test_review_verdict_third_2026_12_19.py
backend/tests/test_rollback_set_aside_2026_12_22.py
backend/tests/test_round6_cut_2026_12_23.py
backend/tests/test_second_reject_holds_2026_12_25.py
backend/tests/test_server_care_2026_12_22.py
backend/tests/test_server_certificate.py
backend/tests/test_server_setup.py
backend/tests/test_service_text_encoding.py
backend/tests/test_shared_web_review.py
backend/tests/test_storage_waits_2026_12_24.py
backend/tests/test_team_addresses.py
backend/tests/test_team_contents_names_2026_12_23.py
backend/tests/test_team_operational_storage.py
backend/tests/test_team_relocation.py
backend/tests/test_training_state_in_project_list.py
backend/tests/test_unclear_answers_hold_2026_12_25.py
backend/tests/test_unmatched_records_2026_12_23.py
backend/tests/test_unread_notices_2026_12_23.py
backend/tests/test_unreadable_files_2026_12_24.py
backend/tests/test_upgrade_authorization.py
backend/tests/test_upgrade_changes_2026_12_23.py
backend/tests/test_upgrade_comparison.py
backend/tests/test_upgrade_first_start_2026_12_23.py
backend/tests/test_upgrade_opinions_corpus.py
backend/tests/test_upgrade_precheck_unread_2026_12_24.py
backend/tests/test_upgrade_return_2026_12_22.py
backend/tests/test_upgrade_return_losses_2026_12_24.py
backend/tests/test_upgrade_settings_2026_12_22.py
backend/tests/test_v2_model_kinds.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_v2_training_failures.py
backend/tests/test_verdict_round5_fixes_2026_12_22.py
```

</details>

<details>
<summary>mvr 개발 서버 전용과 복귀, 서비스 격리 (15개)</summary>

```text
backend/tests/test_crosscheck_deletion_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py
backend/tests/test_crosscheck_deletion_recheck_2_2026_12_24.py
backend/tests/test_crosscheck_good_label_seams_2026_12_26.py
backend/tests/test_crosscheck_integration_repairs_2026_12_27.py
backend/tests/test_crosscheck_rounds_sixth_2026_12_26.py
backend/tests/test_review_security_third_c_au_manual_a_mounted_2026_12_23.py
backend/tests/test_review_security_third_c_fx_verdictout_1_2026_12_23.py
backend/tests/test_review_security_third_ft_adminops_1_2026_12_22.py
backend/tests/test_review_security_third_ft_upgradecmp_1_2026_12_22.py
backend/tests/test_review_security_third_fx_linehard_1_2026_12_22.py
backend/tests/test_review_security_third_fx_verdictout_1_2026_12_22.py
backend/tests/test_review_security_third_rc_line_1_2026_12_22.py
backend/tests/test_return_waiting_pass_2026_12_24.py
backend/tests/test_acceptance_service_sandbox.py
```

</details>

<details>
<summary>mvr 가상 응답 (14개)</summary>

```text
web/e2e/admin-setup.spec.ts
web/e2e/contracts-capture.spec.ts
web/e2e/contracts.spec.ts
web/e2e/held-files.spec.ts
web/e2e/help-report.spec.ts
web/e2e/lifecycle.spec.ts
web/e2e/manual-capture-report.spec.ts
web/e2e/manual-capture.spec.ts
web/e2e/narrow.spec.ts
web/e2e/operation-notices.spec.ts
web/e2e/operation.spec.ts
web/e2e/review-state.spec.ts
web/e2e/server-care.spec.ts
web/e2e/stage-pages.spec.ts
```

</details>

<details>
<summary>mvr HTTP (27개)</summary>

```text
web/e2e-http/admin-setup.spec.ts
web/e2e-http/alert-mail.spec.ts
web/e2e-http/allowed-folders.spec.ts
web/e2e-http/backup-status.spec.ts
web/e2e-http/calibration.spec.ts
web/e2e-http/criterion-change.spec.ts
web/e2e-http/enhancement.spec.ts
web/e2e-http/evaluation-sheet.spec.ts
web/e2e-http/folders.spec.ts
web/e2e-http/label-names.spec.ts
web/e2e-http/lifecycle.spec.ts
web/e2e-http/line-keys.spec.ts
web/e2e-http/line-originals.spec.ts
web/e2e-http/line-review.spec.ts
web/e2e-http/operation-after-changes.spec.ts
web/e2e-http/operation-samples.spec.ts
web/e2e-http/operation.spec.ts
web/e2e-http/operations-retry.spec.ts
web/e2e-http/queue-recovery.spec.ts
web/e2e-http/reject-stop.spec.ts
web/e2e-http/review-state.spec.ts
web/e2e-http/sf-admin.spec.ts
web/e2e-http/stage-pages.spec.ts
web/e2e-http/storage-admin.spec.ts
web/e2e-http/storage-refusal.spec.ts
web/e2e-http/trends.spec.ts
web/e2e-http/upgrade-check.spec.ts
```

</details>

<details>
<summary>팀 서버 브라우저 시험 (14개)</summary>

```text
web/e2e-team/accounts.spec.ts
web/e2e-team/admin-setup.spec.ts
web/e2e-team/allowed-folders.spec.ts
web/e2e-team/first-guide.spec.ts
web/e2e-team/line-resume.spec.ts
web/e2e-team/line-review.spec.ts
web/e2e-team/open-totals.spec.ts
web/e2e-team/photo-work.spec.ts
web/e2e-team/second-label-marks.spec.ts
web/e2e-team/server-care.spec.ts
web/e2e-team/signin.spec.ts
web/e2e-team/sso.spec.ts
web/e2e-team/team-start.spec.ts
web/e2e-team/waiting-pass.spec.ts
```

</details>

<details>
<summary>mvr에서 추가로 확인한 시험 (6개)</summary>

```text
web/e2e/admin-frame.spec.ts
web/e2e/copy-folder-hold.spec.ts
web/e2e/copy-result.spec.ts
backend/tests/test_backup_secrets_by_hand_2026_12_22.py
backend/tests/test_folder_grants_upgrade_2026_12_22.py
backend/tests/test_upgrade_opinions_corpus.py
```

</details>

<details>
<summary>라인 연동 전체에서 변경 사항을 쓰는 파일 (16개)</summary>

```text
integrations/tests/test_collector.py
integrations/tests/test_commission.py
integrations/tests/test_crosscheck.py
integrations/tests/test_crosscheck_line_2026_12_22.py
integrations/tests/test_families.py
integrations/tests/test_line_sequences.py
integrations/tests/test_mqtt_output.py
integrations/tests/test_no_pass.py
integrations/tests/test_no_photo_lost.py
integrations/tests/test_received_result.py
integrations/tests/test_reinstall_2026_12_22.py
integrations/tests/test_replay.py
integrations/tests/test_review_claude_line_2026_12_22.py
integrations/tests/test_review_mqtt_code_2026_12_19.py
integrations/tests/test_server_reasons.py
integrations/tests/test_soak.py
```

</details>

<details>
<summary>mvg pytest 52211179769 (570개)</summary>

```text
backend/tests/test_a_good_role_without_its_label_ends_2026_12_26.py
backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py
backend/tests/test_a_project_is_repaired_before_its_first_request_2026_12_26.py
backend/tests/test_a_stop_is_said_where_people_look_2026_12_25.py
backend/tests/test_acceleration.py
backend/tests/test_acceptance_admission.py
backend/tests/test_acceptance_backup.py
backend/tests/test_acceptance_clock.py
backend/tests/test_acceptance_disk_faults.py
backend/tests/test_acceptance_gpu_loss.py
backend/tests/test_acceptance_inspection_ids.py
backend/tests/test_acceptance_inspection_policy.py
backend/tests/test_acceptance_kill_backup.py
backend/tests/test_acceptance_kill_exclude.py
backend/tests/test_acceptance_kill_import.py
backend/tests/test_acceptance_kill_label.py
backend/tests/test_acceptance_kill_operation.py
backend/tests/test_acceptance_kill_restore.py
backend/tests/test_acceptance_kill_training.py
backend/tests/test_acceptance_object_ids.py
backend/tests/test_acceptance_outbound.py
backend/tests/test_acceptance_rollback_2026_12_22.py
backend/tests/test_acceptance_route_matrix.py
backend/tests/test_acceptance_service_sandbox.py
backend/tests/test_access_review.py
backend/tests/test_alert_mail.py
backend/tests/test_allowed_folders.py
backend/tests/test_annotation_load_failure.py
backend/tests/test_annotation_load_source_spelling.py
backend/tests/test_annotation_save_source_spelling.py
backend/tests/test_annotation_truncated_source.py
backend/tests/test_anomaly_owned_evidence_output.py
backend/tests/test_answer_of_the_model_2026_12_25.py
backend/tests/test_api_endpoints.py
backend/tests/test_api_v2.py
backend/tests/test_api_v2_audit_contract.py
backend/tests/test_api_v2_lifecycle.py
backend/tests/test_api_v2_prelabel.py
backend/tests/test_api_v2_report_cover.py
backend/tests/test_api_v2_reports.py
backend/tests/test_api_v2_segmentation.py
backend/tests/test_api_v2_smartlabel.py
backend/tests/test_api_v2_upload_controls.py
backend/tests/test_archive_import_worker.py
backend/tests/test_archive_labelset_fingerprints.py
backend/tests/test_archive_nested_scopes.py
backend/tests/test_assistant_approval_delivery.py
backend/tests/test_assistant_data_boundary.py
backend/tests/test_assistant_decision_preview.py
backend/tests/test_assistant_job_preview.py
backend/tests/test_assistant_operation_preview.py
backend/tests/test_assistant_photo_edits.py
backend/tests/test_assistant_product_journeys.py
backend/tests/test_assistant_project_removal.py
backend/tests/test_assistant_replies.py
backend/tests/test_assistant_settings_preview.py
backend/tests/test_assistant_subscription.py
backend/tests/test_assistant_subscription_sandbox.py
backend/tests/test_assistant_trends.py
backend/tests/test_assistant_write_values.py
backend/tests/test_audit_class_overrides.py
backend/tests/test_audit_data_changes.py
backend/tests/test_audit_data_input.py
backend/tests/test_audit_decision_threshold.py
backend/tests/test_audit_training_setup.py
backend/tests/test_auto_selector_origin.py
backend/tests/test_automated_trials.py
backend/tests/test_automatic_training_restart.py
backend/tests/test_automation_catalog.py
backend/tests/test_backend_lifespan_cleanup.py
backend/tests/test_backup_holds_what_it_lists_2026_12_25.py
backend/tests/test_backup_lock_wait_2026_12_19.py
backend/tests/test_backup_proof_2026_12_24.py
backend/tests/test_backup_restore_review_2026_12_22.py
backend/tests/test_backup_retry_message.py
backend/tests/test_backup_secrets_by_hand_2026_12_22.py
backend/tests/test_browser_project_mode.py
backend/tests/test_camera_preview_upgrade.py
backend/tests/test_candidate_before_its_answer.py
backend/tests/test_carried_decisions.py
backend/tests/test_check_and_publication_2026_12_23.py
backend/tests/test_compare_readings.py
backend/tests/test_comparison_durable_jobs.py
backend/tests/test_compute_job_api.py
backend/tests/test_compute_label_review.py
backend/tests/test_copy_folder_mark_2026_12_24.py
backend/tests/test_copy_folders_follow_2026_12_23.py
backend/tests/test_copy_moves_2026_12_24.py
backend/tests/test_copy_notices_are_told_2026_12_25.py
backend/tests/test_copy_receipts_2026_12_22.py
backend/tests/test_copy_removal_question_2026_12_24.py
backend/tests/test_copy_retention_2026_12_22.py
backend/tests/test_core_cohort_recipes.py
backend/tests/test_core_execution_recipes.py
backend/tests/test_count_of_both_sides_2026_12_25.py
backend/tests/test_cross_task_comparison.py
backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py
backend/tests/test_crosscheck_allowed_folders_2026_12_20.py
backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py
backend/tests/test_crosscheck_allowed_folders_round3_2026_12_22.py
backend/tests/test_crosscheck_astra_fix_2026_12_20.py
backend/tests/test_crosscheck_deploy_2026_12_22.py
backend/tests/test_crosscheck_drift_2026_12_20.py
backend/tests/test_crosscheck_evalsheet_2026_12_22.py
backend/tests/test_crosscheck_existing_linehard_2026_12_22.py
backend/tests/test_crosscheck_existing_verdictout_2026_12_22.py
backend/tests/test_crosscheck_explain_2026_12_20.py
backend/tests/test_crosscheck_fixes.py
backend/tests/test_crosscheck_followup_2026_12_19.py
backend/tests/test_crosscheck_guard_2026_12_22.py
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
backend/tests/test_crosscheck_regionalign_round2_2026_12_22.py
backend/tests/test_crosscheck_resultcounts_2026_12_22.py
backend/tests/test_crosscheck_review_guard_2026_12_20.py
backend/tests/test_crosscheck_security_2026_12_17.py
backend/tests/test_crosscheck_verdict.py
backend/tests/test_crosscheck_verdict_round5_2026_12_22.py
backend/tests/test_crosscheck_verdict_round6_2026_12_22.py
backend/tests/test_crosscheck_verdict_second_2026_12_19.py
backend/tests/test_damaged_history_loses_no_reject_2026_12_26.py
backend/tests/test_data_workbench_readonly_storage.py
backend/tests/test_dataset_fingerprint.py
backend/tests/test_dataset_import_contract.py
backend/tests/test_dataset_reopen_counts.py
backend/tests/test_dataset_source_status.py
backend/tests/test_dataset_usage.py
backend/tests/test_day_one_calibration.py
backend/tests/test_day_one_routing.py
backend/tests/test_decision_store_creation.py
backend/tests/test_deleted_reject_2026_12_23.py
backend/tests/test_desktop_api_auth.py
backend/tests/test_detection_ap_contract.py
backend/tests/test_dino_synthetic_training_interface.py
backend/tests/test_doubted_values_2026_12_26.py
backend/tests/test_draft_adoption_stats.py
backend/tests/test_draft_adoption_undo.py
backend/tests/test_drift_hold_paths.py
backend/tests/test_drift_watch.py
backend/tests/test_e05_training_binding_contract.py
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
backend/tests/test_embedded_search_strategy.py
backend/tests/test_ended_basis_compares_at_once_2026_12_25.py
backend/tests/test_ended_copies_leave_first_2026_12_25.py
backend/tests/test_ended_name_of_the_good_label_2026_12_26.py
backend/tests/test_evaluation_after_a_move_2026_12_25.py
backend/tests/test_evaluation_archive_scope.py
backend/tests/test_evaluation_by_the_frozen_photos_2026_12_25.py
backend/tests/test_evaluation_calibration_source.py
backend/tests/test_evaluation_proves_its_photos_2026_12_25.py
backend/tests/test_evaluation_recovery.py
backend/tests/test_evaluation_sheet_basis.py
backend/tests/test_evaluation_sheets.py
backend/tests/test_evaluation_training_provenance.py
backend/tests/test_every_candidate_sees_the_region_of_its_search_2026_12_25.py
backend/tests/test_every_page_answers_as_the_doors_2026_12_26.py
backend/tests/test_every_shared_reason_ends_in_a_round_2026_12_25.py
backend/tests/test_evidence_outlook.py
backend/tests/test_extension_root_lane_review.py
backend/tests/test_extension_training_api.py
backend/tests/test_family_warm_start.py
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
backend/tests/test_fixture_pose_json_parity.py
backend/tests/test_flow_batch_cli.py
backend/tests/test_flow_class_save_validation.py
backend/tests/test_flow_comparison_integrity.py
backend/tests/test_flow_debug_cache.py
backend/tests/test_flow_evaluation_folder_split.py
backend/tests/test_flow_export_release.py
backend/tests/test_flow_export_target_identity.py
backend/tests/test_flow_package.py
backend/tests/test_flow_review_guardrails.py
backend/tests/test_flow_runtime_process.py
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
backend/tests/test_getitune_cuda.py
backend/tests/test_getitune_journey.py
backend/tests/test_good_label_change_waits_for_nobody_2026_12_24.py
backend/tests/test_good_label_readers_2026_12_24.py
backend/tests/test_good_label_waiting_2026_12_24.py
backend/tests/test_gpu_pool.py
backend/tests/test_grouped_dataset_views.py
backend/tests/test_held_files_2026_12_27.py
backend/tests/test_history_belongs_together_2026_12_26.py
backend/tests/test_history_entries_2026_12_24.py
backend/tests/test_history_entries_line_2026_12_24.py
backend/tests/test_hold_reasons_across_paths.py
backend/tests/test_home_retrain.py
backend/tests/test_index_fill_2026_12_27.py
backend/tests/test_industrial_adapters.py
backend/tests/test_inspection_carry.py
backend/tests/test_inspection_history.py
backend/tests/test_inspection_ledger_contention.py
backend/tests/test_inspection_region.py
backend/tests/test_inspection_runs.py
backend/tests/test_inspection_shutdown_2026_12_26.py
backend/tests/test_inspection_throughput_equivalence.py
backend/tests/test_inspection_waits_for_its_file_2026_12_25.py
backend/tests/test_installer_first_day.py
backend/tests/test_intake_lineage.py
backend/tests/test_interrupted_copies_2026_12_23.py
backend/tests/test_isolated_worker_imports.py
backend/tests/test_join_admin_2026_12_26.py
backend/tests/test_join_copy_folders_2026_12_23.py
backend/tests/test_join_fixes_2026_12_23.py
backend/tests/test_join_repaired_copies_2026_12_24.py
backend/tests/test_join_secondlabel_2026_12_26.py
backend/tests/test_kept_line_photos.py
backend/tests/test_label_names_2026_12_25.py
backend/tests/test_label_quality_immutable_basis.py
backend/tests/test_label_requests.py
backend/tests/test_label_suggestions.py
backend/tests/test_label_twins_2026_12_25.py
backend/tests/test_labeling_ai.py
backend/tests/test_labeling_loop_composition.py
backend/tests/test_labeling_workflow_features.py
backend/tests/test_labelset_blank_name_boundary.py
backend/tests/test_last_question_before_a_copy_2026_12_25.py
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
backend/tests/test_line_originals.py
backend/tests/test_line_originals_ledger.py
backend/tests/test_line_pass_not_released_2026_12_22.py
backend/tests/test_line_pass_stop_2026_12_22.py
backend/tests/test_line_photo_needs_a_look_2026_12_25.py
backend/tests/test_line_photo_parts.py
backend/tests/test_line_photos_and_first_opinions_2026_12_25.py
backend/tests/test_line_prerequisites_2026_12_22.py
backend/tests/test_line_resend_c5_c10_2026_12_22.py
backend/tests/test_line_timing.py
backend/tests/test_line_unjudgeable_photo_2026_12_22.py
backend/tests/test_local_host_grants.py
backend/tests/test_local_host_linked_sources.py
backend/tests/test_local_host_snapshot_writer.py
backend/tests/test_local_host_staging.py
backend/tests/test_local_location_recovery.py
backend/tests/test_local_trace.py
backend/tests/test_local_training_process.py
backend/tests/test_local_web_app.py
backend/tests/test_local_web_backup_restore.py
backend/tests/test_local_web_cli.py
backend/tests/test_local_web_projects.py
backend/tests/test_local_web_state.py
backend/tests/test_lost_ledger_2026_12_27.py
backend/tests/test_m12_e2e_integration.py
backend/tests/test_manual_earlier_copies_2026_12_25.py
backend/tests/test_many_photos_are_compared_in_a_job_2026_12_25.py
backend/tests/test_masked_frozen_photos_2026_12_25.py
backend/tests/test_missed_count_surfaces.py
backend/tests/test_missed_evidence.py
backend/tests/test_misses_before_good_label_2026_12_24.py
backend/tests/test_mixed_comparison_truth.py
backend/tests/test_model_binding_2026_12_22.py
backend/tests/test_model_bundle_2026_12_22.py
backend/tests/test_model_catalog.py
backend/tests/test_model_comparisons.py
backend/tests/test_model_deployments.py
backend/tests/test_model_files_and_the_pass_folder_2026_12_25.py
backend/tests/test_model_files_unreadable_2026_12_27.py
backend/tests/test_model_fingerprint_2026_12_22.py
backend/tests/test_model_identity_after_a_move_2026_12_24.py
backend/tests/test_model_lifecycle_evidence.py
backend/tests/test_model_without_the_good_class_2026_12_26.py
backend/tests/test_multiclass_label_inference.py
backend/tests/test_names_of_deleted_labels_2026_12_25.py
backend/tests/test_new_user_access.py
backend/tests/test_no_page_compares_photos_2026_12_25.py
backend/tests/test_no_project_waits_for_another_2026_12_25.py
backend/tests/test_no_read_adds_a_file_to_a_designated_model_2026_12_25.py
backend/tests/test_normal_label_revision.py
backend/tests/test_normal_label_upgrade.py
backend/tests/test_notice_fields_2026_12_23.py
backend/tests/test_notice_follow_2026_12_23.py
backend/tests/test_numeric_preparation.py
backend/tests/test_ocr_family.py
backend/tests/test_older_anomaly_inputs_after_a_move_2026_12_24.py
backend/tests/test_older_file_loses_no_reject_2026_12_25.py
backend/tests/test_older_inspection_file_2026_12_25.py
backend/tests/test_one_project_stops_no_start_2026_12_23.py
backend/tests/test_one_verdict_at_every_exit.py
backend/tests/test_one_watch_per_folder_2026_12_24.py
backend/tests/test_only_the_learned_good_class_passes_2026_12_26.py
backend/tests/test_open_totals_2026_12_23.py
backend/tests/test_openvino_output_axis.py
backend/tests/test_operating_model.py
backend/tests/test_operations_stage2.py
backend/tests/test_opinions_2026_12_22.py
backend/tests/test_owned_comparison_fixture_snapshot.py
backend/tests/test_p04_training_api.py
backend/tests/test_papers_first_page_2026_12_24.py
backend/tests/test_parent_selector_summary.py
backend/tests/test_pass_copy_place_2026_12_22.py
backend/tests/test_pass_copy_publications_2026_12_22.py
backend/tests/test_pass_progress.py
backend/tests/test_patch_classification.py
backend/tests/test_patchcore_policy.py
backend/tests/test_per_verdict_copy_files_2026_12_23.py
backend/tests/test_photo_catalogue_creation.py
backend/tests/test_photo_hold_gap_2026_12_22.py
backend/tests/test_photo_input_safety.py
backend/tests/test_photo_pixels.py
backend/tests/test_photo_tiles.py
backend/tests/test_polish_safety.py
backend/tests/test_pretrained_backbone_adapters.py
backend/tests/test_pretrained_file_list.py
backend/tests/test_product_data_api.py
backend/tests/test_product_data_workbench.py
backend/tests/test_product_delivery.py
backend/tests/test_project_annotation_isolation.py
backend/tests/test_project_archive.py
backend/tests/test_project_creation_rule.py
backend/tests/test_project_decision_access.py
backend/tests/test_project_labelsets.py
backend/tests/test_project_migration.py
backend/tests/test_project_roles.py
backend/tests/test_project_update_registration.py
backend/tests/test_project_workspace.py
backend/tests/test_provenance.py
backend/tests/test_python_compatibility.py
backend/tests/test_qa_regressions.py
backend/tests/test_quality_review_share.py
backend/tests/test_queue_in_parts_2026_12_25.py
backend/tests/test_quiet_ledger_2026_12_23.py
backend/tests/test_raw_records_tell_no_waiting_pass_2026_12_25.py
backend/tests/test_reason_of_the_photo.py
backend/tests/test_record_recovery_2026_12_23.py
backend/tests/test_records_keep_what_judged_2026_12_25.py
backend/tests/test_region_hidden.py
backend/tests/test_registered_folder_intake.py
backend/tests/test_reject_taken_back_stays_so_2026_12_26.py
backend/tests/test_rejected_picture_elsewhere_2026_12_25.py
backend/tests/test_release_delivery.py
backend/tests/test_release_gate.py
backend/tests/test_released_folder_copies_2026_12_22.py
backend/tests/test_replaced_copy_2026_12_25.py
backend/tests/test_repro_review_ops_backup_key_marker.py
backend/tests/test_restore_ends_carried_passes_2026_12_23.py
backend/tests/test_retention_preview_binding.py
backend/tests/test_return_copies_2026_12_24.py
backend/tests/test_return_copy_findings.py
backend/tests/test_return_unknown_copies_2026_12_25.py
backend/tests/test_return_waiting_pass_2026_12_24.py
backend/tests/test_review_astra_walk_2026_12_19.py
backend/tests/test_review_claims.py
backend/tests/test_review_claude_allowed_folders_2026_12_22.py
backend/tests/test_review_claude_guard_2026_12_22.py
backend/tests/test_review_claude_perf_2026_12_22.py
backend/tests/test_review_counts.py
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
backend/tests/test_runtime_optimization_api.py
backend/tests/test_runtime_precision_approval.py
backend/tests/test_runtime_release_evidence.py
backend/tests/test_same_name_2026_12_25.py
backend/tests/test_scale_acceptance.py
backend/tests/test_search_after_a_failed_candidate.py
backend/tests/test_search_the_server_chooses.py
backend/tests/test_second_check_draw_2026_12_22.py
backend/tests/test_second_label_2026_12_24.py
backend/tests/test_second_opinion_in_review_2026_12_23.py
backend/tests/test_second_person_and_older_file_2026_12_26.py
backend/tests/test_second_reject_holds_2026_12_25.py
backend/tests/test_secondcheck_undo_2026_12_24.py
backend/tests/test_seen_values_2026_12_24.py
backend/tests/test_server_care_2026_12_22.py
backend/tests/test_server_care_systemd_2026_12_22.py
backend/tests/test_server_certificate.py
backend/tests/test_server_setup.py
backend/tests/test_service_browser_origins.py
backend/tests/test_service_e02.py
backend/tests/test_service_e03.py
backend/tests/test_service_e04.py
backend/tests/test_service_e05.py
backend/tests/test_service_e07.py
backend/tests/test_service_failure_matrix.py
backend/tests/test_service_joint_augmentation.py
backend/tests/test_service_legacy_impact.py
backend/tests/test_service_release_eligibility.py
backend/tests/test_service_s0_06.py
backend/tests/test_service_s0_08.py
backend/tests/test_service_s1_01.py
backend/tests/test_service_s1_02.py
backend/tests/test_service_s1_03.py
backend/tests/test_service_s1_04.py
backend/tests/test_service_s1_05.py
backend/tests/test_service_s1_06.py
backend/tests/test_service_s1_07.py
backend/tests/test_service_s1_08.py
backend/tests/test_service_s1_10.py
backend/tests/test_service_s1_10_types.py
backend/tests/test_service_s2_01.py
backend/tests/test_service_s2_07.py
backend/tests/test_service_s3_01.py
backend/tests/test_service_s3_01_archive.py
backend/tests/test_service_s3_01_corrupt_gallery.py
backend/tests/test_service_s3_01_import_api.py
backend/tests/test_service_s3_01_index.py
backend/tests/test_service_s3_01_index_annotations.py
backend/tests/test_service_s3_07.py
backend/tests/test_service_s3_08.py
backend/tests/test_service_s3_10.py
backend/tests/test_service_s5_09.py
backend/tests/test_service_s6_01.py
backend/tests/test_service_s6_05.py
backend/tests/test_service_s6_07.py
backend/tests/test_service_s6_11.py
backend/tests/test_service_score_contract.py
backend/tests/test_service_text_encoding.py
backend/tests/test_settled_agreement_2026_12_23.py
backend/tests/test_sf_train_device.py
backend/tests/test_sf_train_waiting.py
backend/tests/test_shared_accounts.py
backend/tests/test_shared_security_review.py
backend/tests/test_shared_web_review.py
backend/tests/test_shown_photo_2026_12_22.py
backend/tests/test_single_photo_door_2026_12_25.py
backend/tests/test_smallest_defect_2026_12_24.py
backend/tests/test_source_ci_model_lanes.py
backend/tests/test_sqlite_schema.py
backend/tests/test_start_folders_2026_12_24.py
backend/tests/test_stop_numbers_2026_12_23.py
backend/tests/test_storage_waits_2026_12_24.py
backend/tests/test_stored_misses_2026_12_24.py
backend/tests/test_stored_values_2026_12_26.py
backend/tests/test_studio_cli.py
backend/tests/test_studio_cli_integration.py
backend/tests/test_task_gallery.py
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
backend/tests/test_test_store_isolation.py
backend/tests/test_training_after_a_move_2026_12_25.py
backend/tests/test_training_center_recovery.py
backend/tests/test_training_completion_publication.py
backend/tests/test_training_engine.py
backend/tests/test_training_inventory_parity.py
backend/tests/test_training_preparation_cancellation.py
backend/tests/test_training_progress_history.py
backend/tests/test_training_receipt_recovery.py
backend/tests/test_training_review_regressions.py
backend/tests/test_training_runtime_budget.py
backend/tests/test_training_state_in_project_list.py
backend/tests/test_training_status_observation.py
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
backend/tests/test_v2_drift.py
backend/tests/test_v2_enhancement.py
backend/tests/test_v2_evaluation_charts.py
backend/tests/test_v2_explanations.py
backend/tests/test_v2_field_learning.py
backend/tests/test_v2_label_io_round_trip.py
backend/tests/test_v2_model_kinds.py
backend/tests/test_v2_model_manifests.py
backend/tests/test_v2_model_timing.py
backend/tests/test_v2_operation_trends.py
backend/tests/test_v2_photo_organize.py
backend/tests/test_v2_photo_work.py
backend/tests/test_v2_training_curves.py
backend/tests/test_v2_training_failures.py
backend/tests/test_verdict_enumeration.py
backend/tests/test_verdict_legacy_upgrade.py
backend/tests/test_verdict_merge_2026_12_22.py
backend/tests/test_verdict_round5_fixes_2026_12_22.py
backend/tests/test_verdict_settlement_2026_12_20.py
backend/tests/test_version_metadata_registration.py
backend/tests/test_waiting_inspection_says_so_2026_12_25.py
backend/tests/test_waiting_pass_outputs_2026_12_22.py
backend/tests/test_warm_start.py
backend/tests/test_watch_intake.py
backend/tests/test_watch_replaced_photos.py
backend/tests/test_watch_rule_2026_12_23.py
backend/tests/test_websocket_telemetry.py
backend/tests/test_whole_flow_approval.py
backend/tests/test_whole_flow_evaluation.py
backend/tests/test_whole_flow_runtime_review.py
backend/tests/test_withdrawn_history.py
backend/tests/test_workflow_lifecycle.py
backend/tests/test_zero_escape_exporter.py
```

</details>

## 중간 실행에서 실패했거나 준비 중 오류가 난 항목

중간 결과다. 최종 결과와 구별하려고 실행별로 접어 두었다. 이름에 `test_mg_`가 붙은 것은 원인을 확인하려고 개발 서버에만 만든 임시 시험이다.

<details>
<summary>mvr 사본 첫 실행 (166건)</summary>

```text
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_changed_copy_waits_with_its_reason_until_a_person_decides
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[copy-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[copy-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[kernel-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[kernel-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[links-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_leaves_the_pass_folder_under_a_free_name[links-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[copy-\ubd88\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[copy-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[kernel-\ubd88\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[kernel-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[links-\ubd88\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_copy_outside_the_pass_folder_waits_for_a_name_that_is_taken[links-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_drive_with_a_new_device_number_is_known_by_the_file_itself[False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_drive_with_a_new_device_number_is_known_by_the_file_itself[True]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in both-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in both-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in the review folder-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in the review folder-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_an_older_ledger_has_in_the_pass_folder_does_not_go_back_by_itself[sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_an_older_ledger_has_in_the_pass_folder_does_not_go_back_by_itself[watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_not_the_one_on_record_enters_no_pass_folder_and_leaves_it[bytes]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_not_the_one_on_record_enters_no_pass_folder_and_leaves_it[number]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_not_the_one_on_record_enters_no_pass_folder_and_leaves_it[size]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_not_the_one_on_record_enters_no_pass_folder_and_leaves_it[time]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the folder is opened-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the folder is opened-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the folder is opened-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the record is written-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the record is written-\uc7ac\uac80-\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the record is written-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[copy-while the record is written-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the folder is opened-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the folder is opened-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the folder is opened-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the record is written-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the record is written-\uc7ac\uac80-\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the record is written-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[kernel-while the record is written-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the folder is opened-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the folder is opened-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the folder is opened-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the record is written-\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the record is written-\uc7ac\uac80-\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the record is written-\ud569\uaca9-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_during_the_move_is_left_alone[links-while the record is written-\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_in_the_last_moment_counts_as_nothing[copy]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_in_the_last_moment_counts_as_nothing[kernel]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_that_is_saved_in_the_last_moment_counts_as_nothing[links]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_folder_that_is_silent_for_a_moment_keeps_the_note
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_free_name_given_after_the_time_limit_is_kept
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_long_name_stays_within_the_limit_of_the_volume
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_namesake_in_another_folder_is_not_the_place_of_the_copy[sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_namesake_in_another_folder_is_not_the_place_of_the_copy[watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_pass_of_a_version_without_records_that_is_rejected_after_the_upgrade[another file]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_pass_of_a_version_without_records_that_is_rejected_after_the_upgrade[deleted inspection]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_person_who_passes_the_photo_again_hears_of_another_file[edited-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_person_who_passes_the_photo_again_hears_of_another_file[edited-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_person_who_passes_the_photo_again_hears_of_another_file[exchanged-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_person_who_passes_the_photo_again_hears_of_another_file[exchanged-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_photo_that_could_not_be_written_takes_only_its_own_file_away[False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_receipt_without_a_folder_is_not_ended_by_a_file_of_the_name[sorted-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_receipt_without_a_folder_is_not_ended_by_a_file_of_the_name[watch-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[another-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[another-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[the same-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_reject_is_named_in_the_pass_folder_while_another_file_lies_there[the same-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_stop_while_the_pass_folder_does_not_answer[sorted-somebody writes into the file-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_stop_while_the_pass_folder_does_not_answer[watch-somebody writes into the file-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_after_a_stop_only_the_file_on_record_gets_the_name_back_by_itself[\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_after_a_stop_only_the_file_on_record_gets_the_name_back_by_itself[\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_an_unfinished_folder_loses_the_files_of_the_plan_only
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_an_unfinished_folder_of_the_server_alone_goes_whole
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_another_file_under_the_name_stays_in_the_pass_folder_and_is_named[\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_another_file_under_the_name_stays_in_the_pass_folder_and_is_named[\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[copy-in the last moment]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[copy-while the folder is opened]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[copy-while the record is written]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[kernel-in the last moment]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[kernel-while the folder is opened]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[kernel-while the record is written]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[links-in the last moment]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[links-while the folder is opened]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_that_is_saved_during_the_move_is_not_taken_for_the_photo[links-while the record is written]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_a_file_with_other_bytes_stays_and_is_named
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_nothing_enters_the_pass_folder_or_changes_between_the_others[\ubd88\ud569\uaca9-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_nothing_enters_the_pass_folder_or_changes_between_the_others[\uc7ac\uac80-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[copy-False-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[copy-False-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[copy-True-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[copy-True-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[kernel-False-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[kernel-False-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[kernel-True-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[kernel-True-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[links-False-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[links-False-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[links-True-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_in_another_folder_the_same_photo_leaves_the_pass_folder_and_the_duty_stays[links-True-\uc7ac\uac80]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_nobody_can_say_of_another_folder_that_the_copy_was_taken
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_check_of_the_folder_leaves_a_copy_alone_that_is_on_its_way_in
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_copy_itself_in_the_target_ends_the_duty_whatever_lies_in_the_pass_folder
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a label changes-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a label changes-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a person rejects-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move[a person rejects-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_folder_that_is_away_can_be_taken_off_the_list_and_nothing_else[sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_folder_that_is_away_can_be_taken_off_the_list_and_nothing_else[watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_list_counts_every_line_and_shows_the_newest_first
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_name_that_is_not_needed_any_more_goes_only_with_its_file[bytes]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_name_that_is_not_needed_any_more_goes_only_with_its_file[file]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_old_name_stays_when_it_belongs_to_another_file_by_then
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_same_bytes_under_the_name_are_enough[copy]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_same_bytes_under_the_name_are_enough[kernel]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_same_bytes_under_the_name_are_enough[links]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_status_names_both_files_until_somebody_has_looked[sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_the_status_names_both_files_until_somebody_has_looked[watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_what_leaves_by_its_receipt_is_recorded_at_its_new_place[True-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_what_leaves_by_its_receipt_is_recorded_at_its_new_place[True-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_while_another_file_lies_in_the_pass_folder_its_bytes_elsewhere_end_nothing[\ubd88\ud569\uaca9-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_while_another_file_lies_in_the_pass_folder_its_bytes_elsewhere_end_nothing[\ubd88\ud569\uaca9-True]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_while_another_file_lies_in_the_pass_folder_its_bytes_elsewhere_end_nothing[\uc7ac\uac80-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_while_another_file_lies_in_the_pass_folder_its_bytes_elsewhere_end_nothing[\uc7ac\uac80-True]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_without_a_record_and_without_the_photo_no_file_is_moved[damaged store]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_without_a_record_and_without_the_photo_no_file_is_moved[no row]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_without_a_record_and_without_the_photo_no_file_is_moved[no store]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_without_a_record_the_photo_of_the_inspection_takes_the_copy_out_of_the_pass_folder_only
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ubd88\ud569\uaca9-\uc7ac\uac80-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ubd88\ud569\uaca9-\uc7ac\uac80-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ubd88\ud569\uaca9-\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ubd88\ud569\uaca9-\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\uc7ac\uac80-\ubd88\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\uc7ac\uac80-\ubd88\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\uc7ac\uac80-\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\uc7ac\uac80-\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ud569\uaca9-\ubd88\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ud569\uaca9-\ubd88\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ud569\uaca9-\uc7ac\uac80-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_copy_the_server_moved_still_expires_at_its_new_place[\ud569\uaca9-\uc7ac\uac80-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_does_not_wait_for_the_record_of_its_copy
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ubd88\ud569\uaca9-\ubd88\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ubd88\ud569\uaca9-\ubd88\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\uc7ac\uac80-\uc7ac\uac80-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\uc7ac\uac80-\uc7ac\uac80-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_reject_that_can_only_reach_the_review_folder_is_recorded_there
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_another_writer_creates_folder
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_delayed_record_preserves_different_bytes
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_destination_already_occupied
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_forget_while_recorder_is_busy
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_interrupted_batch_keeps_unlisted_file
FAILED backend/tests/test_crosscheck_deletion_2026_12_24.py::test_move_log_failure_preserves_copy
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_batch_failure_keeps_unlisted_note
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_edited_review_is_not_moved
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_fallback_preserves_concurrent_publication
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_move_refusals_are_for_the_expected_reasons
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_reconnected_volume_requires_proof_per_file
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_reused_name_after_expiration[original]
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_reused_name_after_expiration[replacement]
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_same_bytes_do_not_prove_ownership
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_staged_file_replaced_by_a_person[None]
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_staged_file_replaced_by_a_person[another name]
FAILED backend/tests/test_crosscheck_deletion_recheck_2026_12_24.py::test_staged_file_replaced_by_a_person[other bytes]
FAILED backend/tests/test_crosscheck_deletion_recheck_2_2026_12_24.py::test_failed_copy_removes_only_its_own_output
FAILED backend/tests/test_crosscheck_deletion_recheck_2_2026_12_24.py::test_start_compares_the_pass_file_as_well_as_the_label
FAILED backend/tests/test_storage_waits_2026_12_24.py::test_a_folder_that_is_away_is_named_and_the_copies_follow_when_it_is_back
FAILED backend/tests/test_storage_waits_2026_12_24.py::test_copies_that_do_not_fit_are_counted_until_they_are_written
```

</details>

<details>
<summary>mvr 사본 두 번째 실행 (18건)</summary>

```text
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_changed_copy_waits_with_its_reason_until_a_person_decides
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in both-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in both-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in the review folder-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_file_of_the_name_does_not_end_the_duty_of_a_receipt[in the review folder-watch]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_free_name_given_after_the_time_limit_is_kept
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_receipt_without_a_folder_is_not_ended_by_a_file_of_the_name[sorted-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_receipt_without_a_folder_is_not_ended_by_a_file_of_the_name[watch-False]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_what_leaves_by_its_receipt_is_recorded_at_its_new_place[True-sorted]
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_what_leaves_by_its_receipt_is_recorded_at_its_new_place[True-watch]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_does_not_wait_for_the_record_of_its_copy
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ubd88\ud569\uaca9-\ubd88\ud569\uaca9-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ubd88\ud569\uaca9-\ubd88\ud569\uaca9-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\uc7ac\uac80-\uc7ac\uac80-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\uc7ac\uac80-\uc7ac\uac80-per-verdict]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ud569\uaca9-None-live]
FAILED backend/tests/test_copy_retention_2026_12_22.py::test_a_move_that_was_cut_before_its_record_is_told_by_the_next_look[\ud569\uaca9-None-per-verdict]
FAILED backend/tests/test_return_copy_findings.py::test_entering_and_unsettled_findings_are_each_checked_once
```

</details>

<details>
<summary>mvg 52195410528 (72건)</summary>

```text
ERROR backend/tests/test_compare_readings.py::test_a_backup_of_an_earlier_release_is_compared_once_its_records_are_checked
ERROR backend/tests/test_compare_readings.py::test_a_check_that_does_not_end_is_said_and_no_photo_is_called_unavailable
ERROR backend/tests/test_compare_readings.py::test_a_project_that_cannot_be_opened_ends_the_comparison
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_backup_that_fails_starts_the_untouched_service_again[the tool fails]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_backup_that_fails_starts_the_untouched_service_again[too little space]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_backup_that_is_needed_and_cannot_be_used_is_said_before_the_stop[is cut short]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_backup_that_is_needed_and_cannot_be_used_is_said_before_the_stop[is gone]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_backup_that_is_needed_and_cannot_be_used_is_said_before_the_stop[lacks the file]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_branch_that_cannot_be_put_back_does_not_end_a_return[has moved]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_branch_that_cannot_be_put_back_does_not_end_a_return[is gone]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_branch_that_cannot_be_put_back_does_not_end_a_return[is there]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_branch_that_cannot_be_put_back_does_not_end_a_return[is used by another folder]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_check_that_fails_only_after_the_stop_starts_the_untouched_service_again
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_checkout_that_cannot_be_switched_returns
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_migration_that_changes_data_before_it_fails_leaves_no_trace
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_new_pass_blocks_the_switch_and_only_its_own_approval_lets_it_through
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_new_version_stays_when_the_kept_ledger_does_not_open
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_person_is_refused_before_the_service_stops_when_the_kept_ledger_does_not_open
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_person_returns_to_a_ledger_with_a_damaged_page_after_the_question
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_release_that_cannot_judge_is_a_missing_comparison
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_return_that_ends_before_the_exchange_starts_the_new_version_again
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_return_that_is_cut_short_after_the_exchange_says_so_last_and_goes_on
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_server_that_does_not_name_the_new_revision_has_not_started[another revision]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_server_that_does_not_name_the_new_revision_has_not_started[no revision]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_step_that_fails_after_the_switch_returns_code_and_data[install fails and damages the runtime]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_step_that_fails_after_the_switch_returns_code_and_data[migration fails]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_step_that_fails_after_the_switch_returns_code_and_data[the service does not start]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_a_stop_before_the_switch_names_the_version_it_asked_to_start
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_after_new_records_only_a_person_returns_and_sees_what_is_lost
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_an_upgrade_asks_nothing_uses_the_settings_of_the_service_and_survives_the_receiver_check
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_an_upgrade_that_fails_goes_back_also_when_the_kept_ledger_does_not_open
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_an_upgrade_that_stops_before_the_switch_without_a_version_says_what_the_line_does[the backup]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_an_upgrade_that_stops_before_the_switch_without_a_version_says_what_the_line_does[the stop]
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_an_upgrade_whose_backup_is_gone_starts_the_new_version_again
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_no_version_runs_when_the_new_one_does_not_start_and_the_kept_ledger_is_broken
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_records_made_before_the_start_was_confirmed_stop_the_automatic_return
ERROR backend/tests/test_upgrade_return_2026_12_22.py::test_settings_that_cannot_be_read_stop_the_upgrade_and_an_approval_goes_on_without_a_comparison
FAILED backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the folder-NG-\ubd88\ud569\uaca9]
FAILED backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the folder-None-\uc7ac\uac80]
FAILED backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the folder-OK-\ud569\uaca9]
FAILED backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again[the rename-NG-\ubd88\ud569\uaca9]
FAILED backend/tests/test_crosscheck_allowed_folders_round2_2026_12_22.py::test_full_output_retries_and_blocks_release_during_move
FAILED backend/tests/test_crosscheck_join_recheck_2026_12_23.py::test_late_rename_after_a_reject
FAILED backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py::test_legacy_upgrade_and_replay
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_pass_taken_out_again_expires[sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_pass_taken_out_again_expires[watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_publication_keeps_its_original_write_time
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_missing_output_mark_stops_cleanup
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_withdrawn_pass_is_settled_before_its_copy_record_is_written
FAILED backend/tests/test_join_admin_2026_12_26.py::test_count_restarts_when_a_record_crosses_the_cursor[OK]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[False-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[False-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[True-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[True-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[NG-None-\uc7ac\uac80-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[NG-None-\uc7ac\uac80-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[None-OK-\ud569\uaca9-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[None-OK-\ud569\uaca9-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-NG-\ubd88\ud569\uaca9-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-NG-\ubd88\ud569\uaca9-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-None-\uc7ac\uac80-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-None-\uc7ac\uac80-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_one_busy_output_does_not_hold_the_hourly_check
FAILED backend/tests/test_join_admin_2026_12_26.py::test_one_check_finishes_on_a_running_line
FAILED backend/tests/test_kept_line_photos.py::test_every_reader_of_this_product_finds_a_photo_that_is_a_file
FAILED backend/tests/test_kept_line_photos.py::test_only_the_reader_reads_the_table_of_photos
FAILED backend/tests/test_review_claude_allowed_folders_2026_12_22.py::test_a_withdrawn_pass_is_taken_out_after_the_share_comes_back
FAILED backend/tests/test_review_claude_allowed_folders_2026_12_22.py::test_a_withdrawn_pass_is_taken_out_of_a_renamed_folder[rename-first]
FAILED backend/tests/test_review_claude_allowed_folders_2026_12_22.py::test_a_withdrawn_pass_is_taken_out_of_a_renamed_folder[rename]
FAILED backend/tests/test_review_claude_allowed_folders_2026_12_22.py::test_a_withdrawn_pass_is_taken_out_when_the_folder_answers_again
FAILED backend/tests/test_upgrade_comparison.py::test_the_photo_of_a_line_record_is_found_with_its_bytes
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_a_previous_release_without_the_list_says_by_its_receipts_what_was_a_pass
```

</details>

<details>
<summary>mvr 과거 판정 자료 (1건)</summary>

```text
FAILED backend/tests/test_upgrade_opinions_corpus.py::test_return_reasons_on_the_earlier_inspection_passes
```

</details>

<details>
<summary>mvg 52200843863 (49건)</summary>

```text
FAILED backend/tests/test_copy_folder_mark_2026_12_24.py::test_a_decision_is_stored_while_the_folder_does_not_take_a_new_copy[watch]
FAILED backend/tests/test_copy_folder_mark_2026_12_24.py::test_a_staged_copy_whose_inspection_could_not_be_read_is_still_known_as_never_published
FAILED backend/tests/test_copy_moves_2026_12_24.py::test_a_photo_that_is_passed_again_while_its_folder_is_away_leaves_no_line
FAILED backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_unbounded_rename_under_project_lock[export]
FAILED backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_unbounded_rename_under_project_lock[watch]
FAILED backend/tests/test_crosscheck_admin_copy_folders_2026_12_23.py::test_unowned_file_with_watch_prefix
FAILED backend/tests/test_crosscheck_allowed_folders_round3_2026_12_22.py::test_upgrade_output_and_second_restart
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-False-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-False-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-True-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-True-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-False-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-False-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-True-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-True-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-among the records]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-among the renames]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-before the drive has the renames]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-before the first record]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-before the first rename]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-before the set is written]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[export-between two groups of records]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-among the records]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-among the renames]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-before the drive has the renames]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-before the first record]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-before the first rename]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-before the set is written]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_stop_at_any_point_loses_nothing[watch-between two groups of records]
FAILED backend/tests/test_folder_grants_upgrade_2026_12_22.py::test_the_upgrade_tool_keeps_them_and_prints_the_numbers
FAILED backend/tests/test_interrupted_copies_2026_12_23.py::test_a_copy_that_was_never_published_is_no_missing_part
FAILED backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_that_is_no_copy_of_its_photo_leaves_the_pass_folder_and_follows_nobody[a number the inspection does not have]
FAILED backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_that_is_no_copy_of_its_photo_leaves_the_pass_folder_and_follows_nobody[another name than the copy]
FAILED backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_that_is_no_copy_of_its_photo_leaves_the_pass_folder_and_follows_nobody[other bytes than the photo]
FAILED backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_the_look_moves_replaces_no_other_file
FAILED backend/tests/test_last_question_before_a_copy_2026_12_25.py::test_a_rename_into_the_pass_folder_that_nobody_asked_for_is_not_made
FAILED backend/tests/test_pass_copy_publications_2026_12_22.py::test_an_error_before_the_rename_took_effect_leaves_nothing_behind
FAILED backend/tests/test_released_folder_copies_2026_12_22.py::test_a_statement_about_copies_that_are_gone_from_the_list_is_not_recorded
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_a_pass_that_the_project_holds_takes_such_a_file_out_as_well
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_a_second_such_file_is_told_by_itself
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_after_a_stop_between_its_new_name_and_the_record_the_copy_is_reported_as_missing
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_another_file_under_the_name_of_the_copy_leaves_with_the_reject_and_is_told[export]
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_another_file_under_the_name_of_the_copy_leaves_with_the_reject_and_is_told[watch]
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_it_is_told_after_a_drive_that_confirmed_the_move_only_later
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_it_is_told_after_a_stop_between_the_move_and_the_comparison
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_nothing_changes_where_the_bytes_of_the_photo_are_not_on_record
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_such_a_file_never_goes_back_and_is_never_deleted
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_the_copy_in_another_folder_goes_on_and_the_other_file_is_told
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_the_copy_itself_is_still_looked_for
```

</details>

<details>
<summary>mvg 52202992935 (19건)</summary>

```text
FAILED backend/tests/test_compare_readings.py::test_a_backup_of_an_earlier_release_is_compared_once_its_records_are_checked
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_pass_taken_out_again_expires[sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_pass_taken_out_again_expires[watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_late_publication_keeps_its_original_write_time
FAILED backend/tests/test_join_admin_2026_12_26.py::test_a_missing_output_mark_stops_cleanup
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[False-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[False-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[True-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_settings_hold_and_its_end[True-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[NG-None-\uc7ac\uac80-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[NG-None-\uc7ac\uac80-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[None-OK-\ud569\uaca9-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[None-OK-\ud569\uaca9-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-NG-\ubd88\ud569\uaca9-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-NG-\ubd88\ud569\uaca9-watch]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-None-\uc7ac\uac80-sorted]
FAILED backend/tests/test_join_admin_2026_12_26.py::test_expiry_follows_the_verdict[OK-None-\uc7ac\uac80-watch]
FAILED backend/tests/test_upgrade_return_2026_12_22.py::test_a_new_pass_blocks_the_switch_and_only_its_own_approval_lets_it_through
FAILED backend/tests/test_upgrade_return_2026_12_22.py::test_a_step_that_fails_after_the_switch_returns_code_and_data[the service does not start]
```

</details>

<details>
<summary>mvr 기능 브랜치 대조 (2건)</summary>

```text
FAILED backend/tests/test_upgrade_return_2026_12_22.py::test_a_person_is_refused_before_the_service_stops_when_the_kept_ledger_does_not_open
FAILED backend/tests/test_upgrade_return_2026_12_22.py::test_no_version_runs_when_the_new_one_does_not_start_and_the_kept_ledger_is_broken
```

</details>

<details>
<summary>mvg 52206180744 (9건)</summary>

```text
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-False-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[export-False-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-False-False]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_a_name_that_another_file_has_there_keeps_both[watch-False-True]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_every_file_is_out_before_one_is_read_or_recorded[export]
FAILED backend/tests/test_ended_copies_leave_first_2026_12_25.py::test_every_file_is_out_before_one_is_read_or_recorded[watch]
FAILED backend/tests/test_join_copy_folders_2026_12_23.py::test_a_file_the_look_moves_replaces_no_other_file
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_a_second_such_file_is_told_by_itself
FAILED backend/tests/test_replaced_copy_2026_12_25.py::test_the_copy_in_another_folder_goes_on_and_the_other_file_is_told
```

</details>

<details>
<summary>mvr 사본 위치 추적 (3건)</summary>

```text
FAILED backend/tests/test_mg5_join.py::test_a_file_the_look_moves_replaces_no_other_file
FAILED backend/tests/test_mg5_replace.py::test_a_second_such_file_is_told_by_itself
FAILED backend/tests/test_mg5_replace.py::test_the_copy_in_another_folder_goes_on_and_the_other_file_is_told
```

</details>

<details>
<summary>mvr R334 공동 작업본 (1건)</summary>

```text
FAILED backend/tests/test_r334_registered.py::test_a_line_rejection_withdraws_the_model_pass_of_its_picture_before_the_next_round
```

</details>

<details>
<summary>mvr R334 등록 폴더 (1건)</summary>

```text
FAILED backend/tests/test_r334_registered.py::test_a_line_rejection_withdraws_the_model_pass_of_its_picture_before_the_next_round
```

</details>

<details>
<summary>mvr R334 팀 서버 (1건)</summary>

```text
FAILED backend/tests/test_r334_probe.py::test_finding_7_line_reject_withdraws_same_picture_pass_copy
```

</details>

<details>
<summary>mvr R334 팀 서버 재전송 전 (1건)</summary>

```text
FAILED backend/tests/test_r334_probe.py::test_finding_7_line_reject_withdraws_same_picture_pass_copy
```

</details>

<details>
<summary>mvr R334 공동 작업본 팀 서버 (1건)</summary>

```text
FAILED backend/tests/test_r334_probe.py::test_finding_7_line_reject_withdraws_same_picture_pass_copy
```

</details>

<details>
<summary>mvr R334 폴더 등록 (1건)</summary>

```text
FAILED backend/tests/test_r334_probe.py::test_finding_7_line_reject_withdraws_same_picture_pass_copy
```

</details>

<details>
<summary>mvr R334 별도 검토 파일 (1건)</summary>

```text
FAILED backend/tests/test_r334_probe.py::test_finding_7_line_reject_withdraws_same_picture_pass_copy
```

</details>

<details>
<summary>mvr R398 첫 수집 (1건)</summary>

```text
ERROR backend/tests/test_r398_probe.py
```

</details>

<details>
<summary>mvr R228/R239 (5건)</summary>

```text
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-with its verdict]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the check is off now-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person says good instead-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person took it back-without a verdict of its own]
```

</details>

<details>
<summary>mvr R228/R239 재실행 (5건)</summary>

```text
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-with its verdict]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the check is off now-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person says good instead-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person took it back-without a verdict of its own]
```

</details>

<details>
<summary>mvr 검사 표 준비 (1건)</summary>

```text
FAILED backend/tests/test_mg_exits.py::test_exits[2026-12-22-settlement-43]
```

</details>

<details>
<summary>mvr 출력 이름 확인 (1건)</summary>

```text
FAILED backend/tests/test_mg_exits.py::test_exits[2026-12-22-settlement-47]
```

</details>

<details>
<summary>mvg 52211179769 (11건)</summary>

```text
FAILED backend/tests/test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else
FAILED backend/tests/test_alert_mail.py::test_only_daily_alert_survives_reopen_and_first_delivery_failure
FAILED backend/tests/test_join_admin_2026_12_26.py::test_the_record_follows_a_move_between_publication_and_receipt
FAILED backend/tests/test_notice_fields_2026_12_23.py::test_every_operating_notice_has_a_body_mail_and_page_names
FAILED backend/tests/test_queue_in_parts_2026_12_25.py::test_a_file_with_other_bytes_records_nothing_and_is_left_to_a_person[export]
FAILED backend/tests/test_queue_in_parts_2026_12_25.py::test_a_file_with_other_bytes_records_nothing_and_is_left_to_a_person[watch]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-with its verdict]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[agreed after it was given back-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the check is off now-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person says good instead-without a verdict of its own]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject_is_a_defect_opinion[the first person took it back-without a verdict of its own]
```

</details>

<details>
<summary>mvr 확인 대기 사유 (3건)</summary>

```text
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_a_second_persons_agreement_with_a_reject[the first person says good instead-with its verdict-100]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_an_answer_to_another_decision_is_none[agreed before it was withdrawn]
FAILED backend/tests/test_return_waiting_pass_2026_12_24.py::test_an_answer_to_another_decision_is_none[decided once more]
```

</details>

<details>
<summary>mvr 두 번째 병합 첫 대조 (7건)</summary>

```text
FAILED backend/tests/test_alert_mail.py::test_only_daily_alert_survives_reopen_and_first_delivery_failure
FAILED backend/tests/test_join_admin_2026_12_26.py::test_the_record_follows_a_move_between_publication_and_receipt
FAILED backend/tests/test_mg_newjoint.py::test_catalogue_opens_in_earlier_version
FAILED backend/tests/test_notice_fields_2026_12_23.py::test_every_operating_notice_has_a_body_mail_and_page_names
FAILED backend/tests/test_queue_in_parts_2026_12_25.py::test_a_file_with_other_bytes_records_nothing_and_is_left_to_a_person[export]
FAILED backend/tests/test_queue_in_parts_2026_12_25.py::test_a_file_with_other_bytes_records_nothing_and_is_left_to_a_person[watch]
FAILED backend/tests/test_upgrade_changes_2026_12_23.py::test_the_lists_cover_what_the_product_writes
```

</details>

<details>
<summary>mvr 두 번째 병합 두 번째 대조 (1건)</summary>

```text
FAILED backend/tests/test_join_admin_2026_12_26.py::test_the_record_follows_a_move_between_publication_and_receipt
```

</details>

<details>
<summary>mvr 임시 사본 시험 수집 (1건)</summary>

```text
ERROR backend/tests/test_mg_pub.py
```

</details>

<details>
<summary>mvr 사본 위치 재현 (1건)</summary>

```text
FAILED backend/tests/test_mg_pub.py::test_the_record_follows_a_move_between_publication_and_receipt
```

</details>

<details>
<summary>mvg 52223764301 (27건)</summary>

```text
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_damaged_ledger_of_a_project_that_was_deleted_since_is_named
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_healthy_ledger_beside_a_damaged_one_keeps_its_passes[opened]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_healthy_ledger_beside_a_damaged_one_keeps_its_passes[switching]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-held]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-reject]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-review]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-unknown]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-held]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-reject]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-review]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-unknown]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_only_a_kept_verdict_keeps_a_copy_in_the_pass_folder[list-a record that cannot be read]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_only_a_kept_verdict_keeps_a_copy_in_the_pass_folder[list-a reject that nothing waits for]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_only_a_kept_verdict_keeps_a_copy_in_the_pass_folder[list-no record]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_the_record_of_something_else_is_no_word_about_the_photo[a run whose name begins the same-\ud569\uaca9]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_the_record_of_something_else_is_no_word_about_the_photo[a skipped frame-\ud569\uaca9]
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_copy_that_the_kept_data_does_not_know_leaves_and_is_named
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_line_break_in_a_name_makes_no_second_line
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_return_that_was_cut_short_still_names_every_copy
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_return_without_a_copy_made_since_moves_nothing[compares]
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_return_without_a_copy_made_since_moves_nothing[does not compare]
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_return_without_a_copy_made_since_moves_nothing[not known]
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_second_return_moves_nothing_twice
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_a_copy_that_was_not_let_into_the_pass_folder_is_not_named[copy_name_taken]
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_a_copy_that_was_not_let_into_the_pass_folder_is_not_named[copy_not_on_record]
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_a_long_list_is_counted_on_the_screen_and_whole_in_the_file
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_the_files_that_stay_in_a_pass_folder_are_named_before_and_after_a_return
```

</details>

<details>
<summary>mvr 예전 장부 대조 (10건)</summary>

```text
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-held]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-reject]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-review]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[from a backup-unknown]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-held]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-reject]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-review]
FAILED backend/tests/test_return_copies_2026_12_24.py::test_a_pass_of_the_new_release_leaves_the_pass_folder[kept copy-unknown]
FAILED backend/tests/test_return_unknown_copies_2026_12_25.py::test_a_copy_that_the_kept_data_does_not_know_leaves_and_is_named
FAILED backend/tests/test_upgrade_return_losses_2026_12_24.py::test_the_files_that_stay_in_a_pass_folder_are_named_before_and_after_a_return
```

</details>
