# 사진·라벨·학습·모델 쓰기 대조 (2026-12-29)
판정은 **현 상태로 부적합**입니다.
방금 고친 불량 라벨이 삭제됐고, 불량으로 보고 선택한 칸이 양품으로 바뀐 뒤에도 이동이 승인됐습니다. 실제 검사에서 불량이 합격한 사례까지 확인한 것은 아닙니다.

## 확인한 문제

한 프로젝트 담당자가 두 탭을 쓰거나 요청 하나가 늦게 도착하는 경우입니다. 표의 D 번호는 새 테스트의 사유와 같습니다. MAJOR 11건과 MEDIUM 4건 중 D15는 화면 코드만 읽어 확인했습니다. 나머지 14건은 개발 서버에서 재현했습니다. 테스트 이름은 `backend/tests/`, 서버 파일은 `backend/api/v2/`, 화면 파일은 `web/src/` 기준입니다.

|번호|심각도|위치|처음 본 상태와 그 뒤의 변경|실제 결과|기대 결과|근거|
|---|---|---|---|---|---|---|
|D04|MAJOR|`routes.py:1526–1551`, `api/http/index.ts:1013`|‘별도’가 불량 칸일 때 이동을 보냅니다. 도착 전에 다른 탭이 ‘별도’를 양품으로 지정합니다.|기존 사진 판은 그대로여서 200, 새 양품 칸에 저장됩니다.|양품 지정이 달라졌음을 알리고 기존 분류를 유지합니다.|이동 직전 양품 지정과 이동 후 사진을 대조했습니다.|
|D02|MAJOR|`routes.py:806–823`, `api/http/index.ts:722`|옛 이름의 프로젝트 삭제 창을 연 뒤 이름을 고치고 한 장을 NG로 바꿉니다.|200, 새 이름과 사진 4장 전체 삭제를 응답합니다.|확인한 프로젝트 내용이 달라졌다고 거절합니다.|삭제 뒤 같은 프로젝트를 다시 읽었습니다.|
|D01|MAJOR|`routes.py:1709–1729`, `api/http/index.ts:1039`|OK 사진 한 장 또는 두 장을 고른 뒤 한 장을 다른 탭에서 NG로 고칩니다.|일반 삭제가 수정된 사진까지 모두 지웁니다.|한 장이라도 바뀌면 전부 남기고 다시 확인하도록 합니다.|한 장·묶음 모두 삭제 후 목록을 대조했습니다.|
|D03|MAJOR|`photo_work.py:502–516`|제외함에서 영구 삭제를 확인하는 사이 같은 사진을 복원하고 NG로 바꾸고 다시 제외합니다.|같은 번호의 두 번째 제외 건을 지워 목록이 0장입니다.|처음 본 제외 건이 끝났음을 알리고 새 건을 보존합니다.|제외함을 다시 조회했습니다.|
|D11|MAJOR|`lifecycle.py:483–490`, `screens/train/ModelDelete.tsx:141–147`|‘임시’ 모델 삭제를 확인하는 사이 이름을 ‘보존’으로 바꾸고 검증용 메모를 답니다.|같은 번호라서 가중치 파일이 없어집니다.|다른 이름으로 바뀐 모델을 지우기 전에 거절합니다.|변경 응답과 ONNX 파일의 전후 존재를 비교했습니다.|
|D07|MAJOR|`defect_book.py:237–247`|쓰지 않는 ‘흠’의 옛 정의를 보고 삭제를 보냅니다. 도착 전에 이름표를 다시 만들어 정의를 고치고 이름표를 지웁니다.|옛 요청이 같은 이름의 새 정의를 지웁니다.|정의서 판이 달라져 거절합니다.|두 번 모두 사라진 종류 목록에서 문장을 확인한 뒤 삭제하고 재조회했습니다.|
|D08|MAJOR|`photo_work.py:394–435`, `screens/data/PhotoWork.tsx:78–87`|첫 제외 알림의 되돌리기 요청을 늦춥니다. 그 사이 복원·NG 수정·재제외합니다.|새 제외 결정을 취소해 사진이 다시 포함됩니다.|첫 제외 건만 되돌릴 수 있어야 합니다.|첫 응답 번호로 복원한 뒤 제외함을 조회했습니다.|
|D05|MAJOR|`smallest_defect.py:205–217`|8픽셀을 보고 16을 제출합니다. 그 사이 2픽셀로 강화한 설정이 먼저 저장됩니다.|200, 재조회하면 16픽셀입니다.|2픽셀 결정을 유지하고 변경 사실을 알립니다.|저장 응답 및 설정 재조회입니다.|
|D06|MAJOR|`enhancement.py:148–162`|감마 0.5 전처리 해제 요청 전에 다른 탭에서 0.7로 교체해 둡니다.|200, 새 전처리까지 사라집니다.|교체된 설정을 남기고 해제를 거절합니다.|저장 뒤 recipe가 null입니다.|
|D09|MAJOR|`routes.py:669–695`, `api/http/index.ts:714`|같은 프로젝트 이름을 편집한 두 탭에서 이전 이름을 보고 작성한 요청이 늦게 도착합니다.|먼저 저장한 새 이름이 덮입니다.|이미 바뀐 이름을 확인하도록 합니다.|두 PATCH 뒤 이름을 재조회했습니다.|
|D15|MAJOR|`screens/reading/ReadingResult.tsx:418–449`, `api/readingHooks.ts:110–129`|전사 ‘가’를 임시 저장하고 응답 전에 ‘나’로 고칩니다.|성공 응답이 오면 입력이 ‘가’로 되돌아가고 저장했다고 표시합니다.|미전송 ‘나’가 편집 중인 값으로 남아야 합니다.|D의 클릭 순서와 호출부 독해입니다.|
|D10|MEDIUM|`api/labelQuality.ts:151`, `defect_book.py:150`|등록한 ‘가/나’가 정의서 목록에 보입니다. 화면과 같이 슬래시를 %2F로 바꾸고 올바른 판으로 저장합니다.|등록한 이름인데도 404 Not Found로 저장할 수 없습니다.|목록에 표시된 그 종류에 저장합니다.|등록·조회·PUT·재조회 순서입니다.|
|D12|MEDIUM|`routes.py:408–431,450–457`|새 프로젝트의 초기 검사 유형을 쓸 때 저장 공간이 부족합니다. 오류 뒤 다시 만듭니다.|507 뒤 재시도는 201입니다. 같은 이름 두 건 중 처음 것에는 요청한 유형이 없습니다.|실패한 첫 요청이 불완전한 프로젝트를 목록에 남기지 않아야 합니다.|두 응답과 목록의 번호·유형을 대조했습니다.|
|D13|MEDIUM|`acceleration.py:898–914,650–668`|가속 동등성 확인의 첫 기록에 쓰기 오류가 납니다.|500 뒤 실제 작업 없이 재요청은 409로 막힙니다. 같은 서버 프로세스의 다른 프로젝트도 시작할 수 없습니다.|실행하지 못했으면 다음 요청이 자리를 얻어야 합니다.|두 번 요청해 첫 기록 함수가 한 번만 불린 것을 확인했습니다. 다른 프로젝트에 미치는 영향은 코드로 확인했습니다.|
|D14|MEDIUM|`photo_work.py:502–516`|제외 사진 한 장의 영구 삭제에서 파일 삭제만 실패합니다.|500 뒤 제외함 0장, 실제 파일 1개입니다. 재요청도 404입니다.|제외함에 남아 있거나 재시도 시 정리를 마쳐야 합니다.|파일 오류를 거둔 뒤 목록과 재시도 후의 파일을 대조했습니다.|

## A. 요청별 대조표

기준은 533d906863입니다. 먼저 짧은 스크립트로 `web/src/api/generated.ts`의 POST·PUT·PATCH·DELETE 블록을 뽑고 본문 형식 이름을 풀어 최상위 필드와 질의·헤더를 나열했습니다. 지정한 경로가 90개입니다. `labels`의 이전 주소 두 개와 조회용 POST도 셌습니다. 검사 시작 세 주소, 별도 `label-requests`·`operations-status` 등 목록 밖 주소는 세지 않았습니다.

주소 앞에는 `/api/v2/projects/{project_id}/`가 붙습니다. 프로젝트 자체와 예제는 `/api/v2/`에서 시작합니다. 물음표는 형식상 선택 사항입니다. 질의는 query, 헤더는 header 뒤에 적었습니다. 공통 인증·시간대·콘텐츠 형식은 생략했습니다. 생성 파일에 없는 비교용 헤더는 HTTP 어댑터와 서버에서 보충했습니다. 서버가 선택적으로 받지만 해당 일반 화면에서 보내지 않는 헤더는 별표로 표시했습니다. `If-Match*`가 있으면 서버가 프로젝트 상태를 비교하고 불일치하면 412를 보냅니다(`routes.py:553–556`). 별도 표기가 없으면 이 비교도 해당 잠금 안에 있습니다. 14번은 취소 동작 전, 43번은 평가 전입니다. 본문과 질의는 공백으로 분리했습니다. 프로젝트 변경용 별도 승인 경로는 범위 밖입니다.

표는 전송 가능한 필드를 적었습니다. 화면이 그 필드를 쓰는지 구분할 때는 `web/src/api/`의 실제 요청도 읽었습니다. 예컨대 3번의 일반 이름 변경은 이름만, 양품 지정은 화면의 판과 필요할 때 `unsettledMisses`도 보냅니다(`http/index.ts:255–273,714–734`). 17번 items는 사진 번호·판과 채택·기각할 초안 번호입니다. 37번의 운영 모델 지정 창은 기존 모델 번호와 양품·영역 판을 전달합니다(`hooks.ts:1505–1516`). 55번의 현 화면은 `http/index.ts:1412`의 운영 상태 경로를 씁니다. 44번은 설비가 호출합니다. 이전 이름표 주소, 80~82번처럼 일반 웹 호출을 찾지 못한 경우에는 서버 입력으로 대조했습니다.

근거 파일은 `backend/api/v2/이름.py`입니다. L은 프로젝트 잠금을 잡고 비교부터 반영까지, T는 프로젝트 상태 트랜잭션, DB는 명시한 DB 안에서 처리한다는 뜻입니다. 파일·다른 DB·백그라운드 작업까지 한 번에 확정된다는 뜻은 아닙니다. ‘없음’은 대상을 찾지 못해 거절하는 경우입니다. 거절은 따로 적지 않으면 새 상태 본문 없이 사유만 옵니다. 재전송은 같은 요청이 직후 다시 도착한 경우입니다. 표는 코드 독해 결과이며 실행한 사례는 아래에 구분합니다.

|순번|요청|화면의 판단 근거|전송 필드|비교와 저장 경계|도중 변경|재전송|서버 위치|
|---:|---|---|---|---|---|---|---|
|1|`POST projects`|새 이름·종류·초기 기준|`name,task?,teamDefaultRole?,directionEnabled?,variant?,normalLabel?,missRateTarget?,targetReviewShare?,reviewThreshold?`|이름·엔진 검사 후 폴더 생성, 별도 T|같은 이름 허용|새 프로젝트|`routes.py:398`|
|2|`DELETE projects/{project_id}`|이름을 확인한 프로젝트와 안의 자료|`header If-Match*`|L 작업·열림·보호 확인, 웹은 이전 이름·수량 없음|현 폴더 전체 삭제|없음|`routes.py:781`|
|3|`PATCH projects/{project_id}`|이름·양품 이름표·목표·방향|`name?,directionEnabled?,variant?,normalLabel?,missRateTarget?,targetReviewShare?,reviewThreshold?,fieldSettings?,unsettledMisses? header If-Match?,X-MV-Project-Review*`|L 정책은 If-Match 비교(양품 필수), 별도 헤더가 있으면 이름·상태 대조, 이름 파일과 기준 T는 별도|정책 불일치 거절, 이름·방향은 덮음|정책 판 변경 시 거절, 이름 재저장|`routes.py:633`|
|4|`DELETE defect-book/classes/{cls}`|사라진 종류의 정의|`–`|T 현재 종류 아님·항목 존재|다시 쓰는 중이면 거절, 같은 이름으로 다시 남은 정의는 삭제|없음|`defect_book.py:237`|
|5|`PUT defect-book/classes/{cls}`|종류별 문장·기준|`definition?,criteria?,expectedVersion?`|T 종류 존재·제출한 책 판|판 다르면 새로 고침 안내, 이름 재사용은 별개|판 있으면 거절|`defect_book.py:150`|
|6|`POST defect-book/classes/{cls}/references`|선택 사진·종류·구분·설명|`photoId,kind,caption?`|T 원본·반대 예·한도 검사, 사진 판 없음|같은 이름·번호면 추가|한도까지 추가|`defect_book.py:181`|
|7|`DELETE defect-book/references/{ref}`|기준 사진 하나|`–`|T 참조 번호 존재|없음, 내용 재비교 없음|없음|`defect_book.py:219`|
|8|`POST enhancement/preview`|선택 사진 처리 전후|`photoId,recipe`|읽은 사진·처리법으로 계산|현 자료 사용 또는 오류|재계산|`enhancement.py:190`|
|9|`PUT enhancement/recipe`|기존 전처리에서 바꿀 값|`recipe`|T 작업·방법·크기 검사, 이전 값 없음|덮음|같은 값|`enhancement.py:148`|
|10|`POST enhancement/training`|복원용 원본·목표 쌍과 설정|`pairs,degradation?,epochs?,seed?,learningRate?`|L 작업 확인·입력 동결, 이후 쌍 검사, 화면 판 없음|현 조합 검사, 부적합 거절|진행 중 거절, 이후 새 작업|`enhancement.py:393`|
|11|`POST imports`|끌어온 파일 묶음·경로·칸|`query jobId? files,relativePaths?,label? header Idempotency-Key?`|L+DB 접수 단계, 키별 경로·내용·이름표 지문|같은 키 다른 내용 거절, 대상 칸은 현재 이름|새 접수에 같은 키면 기존 작업, 사용한 접수 번호는 단계 오류 가능|`routes.py:1046`|
|12|`POST imports/reserve`|전송 예정 파일|`paths?`|작업 잠금·슬롯·경로 기록|목록 비교 없음|새 예약 또는 한도 거절|`receiving.py:49`|
|13|`PUT inspection-region`|검사할 안팎과 제외 영역|`expectedRevision,include?,outside?,outsideReason?,exclude?,note?`|L+DB 이전 판·가린 영역과 라벨 충돌|409와 현 판|판 증가 후 거절, 같은 영역은 변경 없이 반환|`inspection_region.py:994`|
|14|`POST jobs/{job_id}/cancel`|선택 작업 진행 상태|`header If-Match*`|종류별 잠금에서 상태 조회, 일부 중단 신호는 밖|끝났으면 거절|중지 중·중지면 상태, 종류별 차이|`routes.py:2949`|
|15|`POST label-draft-jobs/{jid}/cancel`|생성 중 초안 작업|`–`|작업 잠금, 실행 여부|종료 거절|진행 중 같은 신호|`label_drafts.py:899`|
|16|`POST label-drafts/convert`|사진·박스·종류|`photoId,label,boxes`|현재 종류와 좌표 확인 후 초안 DB, 읽기와 분리|현재 사진으로 생성, 없는 종류 거절|추가 가능|`label_drafts.py:820`|
|17|`POST label-drafts/decide`|사진별 채택·기각 목록|`items[photoId,revision,accept,reject]`|T 사진 판·초안 번호·원본 해시·종류, 정리는 뒤|항목별 conflicts, 나머지는 저장|바뀐 판 또는 없는 초안으로 충돌|`label_drafts.py:936`|
|18|`POST label-drafts/examples`|예시 기반 대상 목록|`photoIds`|현재 미확인만, 실행 중 기존 초안 재조회, 별도 DB|대상 건너뜀 가능|진행 중 거절, 이후 기존 초안 박스는 제외|`label_drafts.py:852`|
|19|`POST label-drafts/similar`|기준 박스·점과 전파 대상|`photoId,box?,boxId?,point?,label?,photoIds,sensitivity?,turns?`|현 사진 읽고 초안 DB 따로 저장|현 자료로 검색, 부적합 거절|여러 장 진행 중 거절, 완료 후 다시 검색·추가 가능|`label_drafts.py:792`|
|20|`POST label-imports`|올린 파일·해석 조건|`query options files,relativePaths?,label?`|L 계획 산출, 토큰 없으면 임시 보관|토큰 없으면 미리보기 갱신, 있으면 대조|다시 계산|`label_exchange.py:1255`|
|21|`POST label-imports/apply`|미리 본 대응·덮어쓰기|`format,reviewed,reviewEmpty?,duplicatePolicy?,replaceExisting?,replaceConfirmed?,leaveOutFaulty?,firstCornerAtHead?,mapping?,previewToken,jobId?,folder?`|L 토큰 재산출·선택 확인|다르면 다시 보기 요구|적용 후 임시본을 지워 만료 거절|`label_exchange.py:1272`|
|22|`POST label-imports/folder`|폴더와 대응표|`format,reviewed,reviewEmpty?,duplicatePolicy?,replaceExisting?,replaceConfirmed?,leaveOutFaulty?,firstCornerAtHead?,mapping?,previewToken?,jobId?,folder?`|폴더 읽기 후 L 계획·토큰|토큰 차이 거절, 이름 문제 별도|미리보기 재계산, 적용은 21과 같음|`label_exchange.py:1237`|
|23|`PUT label-quality/settings`|라벨 일치 기준|`agreementThreshold`|T 입력 범위, 이전 값 없음|덮음|감사 기록 추가|`label_quality.py:850`|
|24|`DELETE labels`|비어 보인 이름표|`query label header If-Match*`|L 현재 이름·사용 수·근거 보호|사용 중 거절, 같은 이름 빈 칸은 삭제|없음|`routes.py:1855`|
|25|`PATCH labels`|선택한 이름표와 새 이름|`query label name header If-Match*`|L 현재 이름·충돌·보호한 옛 이름 검사|새 이름 충돌 거절, 옛 이름 재사용 시 현 칸 변경|옛 이름 없으면 거절|`routes.py:1780`|
|26|`POST labels`|새 칸 이름|`name header If-Match*`|L 중복·예약 이름 검사|409 중복|중복 거절|`routes.py:1751`|
|27|`DELETE labels/{label}`|옛 경로의 빈 칸|`header If-Match*`|L 24와 동일|사용 중 거절, 재사용 빈 칸 삭제|없음|`routes.py:1846`|
|28|`PATCH labels/{label}`|옛 경로의 칸 이름|`name header If-Match*`|L 25와 동일|충돌 거절, 재사용 칸 변경|옛 이름 없으면 거절|`routes.py:1769`|
|29|`POST models/compare`|비교할 모델들|`models`|평가 작업, 입력 기록·분할·파일 확인, 화면 판 없음|비교 불가 거절 또는 현 기준 계산|재계산·저장 점수 활용 가능|`training_options.py:1248`|
|30|`POST models/unseen`|미사용 사진과 모델 조합|`models,revision`|계산 전후 판 대조, 결과 DB 별도|거절, 수치는 미리보기에서 다시 확인|진행 중 거절, 이후 재실행|`unseen_comparison.py:399`|
|31|`POST models/unseen/stop`|해당 비교 중단|`models,revision`|작업 잠금, 진행 중 요청 전체 일치|불일치도 같은 접수 응답, 중단 안 함|같은 조합 재실행도 신호 대상|`unseen_comparison.py:444`|
|32|`DELETE models/{model_id}`|지울 모델·남은 파일|`query cleanupOf? header If-Match*`|L 운영·작업·참조 보호, 정리 때만 삭제 시각|보호 시 거절, 설명 바뀌어도 삭제|기존 시각 반환·정리 재시도|`lifecycle.py:482`|
|33|`PATCH models/{model_id}`|모델 이름·메모|`name?,note?,expectedName?,expectedNote?`|L+T 보낸 이전 필드 비교|다르면 충돌, 생략 시 덮음|이전 값 다르면 거절|`training_options.py:1985`|
|34|`PUT models/{model_id}/acceleration`|가속 적용·해제|`runtime,checkId?`|모델 확인, 기록 삭제와 이력 분리|적용 거절, 해제는 현 파일 삭제|해제 상태|`acceleration.py:934`|
|35|`POST models/{model_id}/acceleration/checks`|모델·실행 방식|`runtime`|작업 잠금 중 중복 검사·지문 확보, 저장은 밖|실행 중 거절|새 측정 또는 거절|`acceleration.py:893`|
|36|`POST models/{model_id}/acceleration/checks/{check_id}/cancel`|진행 중 동등성 확인|`–`|메모리 작업의 프로젝트·모델 대조|끝났으면 거절|남아 있으면 같은 신호|`acceleration.py:924`|
|37|`PUT models/{model_id}/active`|운영 모델과 후보·양품·영역|`reason?,expectedActiveModelId?,expectedNormalRevision?,expectedRegionRevision?`|현 운영 번호·판 확인, T에서 운영·양품·영역·현장 비교 재확인|변경 시 거절, 후보 설명 판 없음|기존 운영 번호 조건에 따라 거절|`designation.py:1198`|
|38|`POST models/{model_id}/aligned-crop`|업로드와 자르기 방식|`query mode? file`|모델·파일·한 박스 정렬 검사, 결정 저장 없음|현 모델로 계산 또는 오류|재계산|`oriented_family.py:20`|
|39|`PUT models/{model_id}/auto-ok`|예외 사유·한계 수치|`expectedRegionRevision?,enabled,writtenReason?,reason,threshold header If-Match`|T If-Match·모델·근거·수치, 허용 불가|제한 변경 거절|해제 조건 유지 시 이력 추가 가능|`routes.py:4055`|
|40|`POST models/{model_id}/calibration`|제안 기준과 근거|`expectedPreviewRevision?,expectedRegionRevision?,reason,expected`|L+DB 제안값·미리보기 판·준비 상태|재확인 요구|변경 없음 또는 충돌|`calibration.py:858`|
|41|`POST models/{model_id}/calibration/rollback`|되돌릴 적용 건|`expectedApplyId?,expectedRegionRevision?,reason`|T 영역·운영 모델·적용 번호|거절|되돌릴 건 없음 또는 충돌|`calibration.py:910`|
|42|`POST models/{model_id}/enhancement/audit`|전처리와 원 모델의 비교|`name,method,scale?,strength?,sigma?,regularization?,clipLimit?,gamma?,referenceGrid?,modelId?`|L 고정 분할·원본 해시·처리법|파일 다르면 오류|재계산|`enhancement_audit.py:180`|
|43|`POST models/{model_id}/evaluations`|현재 이름표로 다시 평가|`query expectedRegionRevision? header If-Match*`|시작 때 자료 고정, T 게시 때 삭제·영역·양품 판·파일 확인|해당 변경 거절, 개별 라벨은 시작 때 값|새 평가 가능|`routes.py:4347`|
|44|`POST models/{model_id}/infer`|설비가 보낸 사진·부품·모델|`file query timeoutSeconds?,bundleId?,partId?,commissioningRun?,remainingMs?,capture? header Idempotency-Key?`|L에서 운영 기준 조회, 키는 모델·이름·내용 해시·제한 시간·묶음·부품으로 예약, 기록과 전달 분리|불일치·기한·보류 재검사|처리 중 503, 같은 키면 현재 판정 재확인, 합격 재사용 제한|`line_inference.py:962`|
|45|`POST models/{model_id}/ocr/fine-tune`|원 리더와 확정 전사|`epochs?`|L+DB 접수, 준비 때 확정문과 중복 검사|현 전사 동결, 충돌 시 작업 실패|진행 중 거절, 이후 새 작업|`ocr_learning.py:211`|
|46|`POST models/{model_id}/ocr/transcripts/import`|전사 표의 모든 행|`csv`|T 사진별 전사 판·영역 수|하나라도 다르면 전체 거절|판 충돌|`ocr_learning.py:41`|
|47|`PUT models/{model_id}/photos/{photo_id}/transcript`|사진·리더별 입력 문장|`texts,revision`|T 전사 판과 영역|충돌 시 다시 열기|판 충돌|`ocr_family.py:508`|
|48|`POST models/{model_id}/photos/{photo_id}/transcript/accept`|확정할 전사 초안|`revision`|T 전사 판·초안|변경 거절|판 충돌|`ocr_family.py:530`|
|49|`POST models/{model_id}/predict`|시험할 사진과 모델|`query explain? file`|요청 파일·모델 확인, 예측 경로|현 조건 계산 또는 거절|재계산|`routes.py:3557`|
|50|`POST models/{model_id}/reports`|모델 보고서|`–`|L 대상·슬롯과 작업 등록, 작성은 별도|현재 결과로 생성 또는 작업 실패|별도 작업 또는 혼잡|`reports.py:160`|
|51|`POST models/{model_id}/timing`|선택 모델 처리 시간|`–`|파일·현재 표본 검사, 측정 파일 별도|측정 불가 거절 또는 현재 표본 사용|다시 측정|`model_timing.py:352`|
|52|`POST ocr/readers`|영역·리더·보정 전사|`referencePhotoId,detector?,recognizer?,enhanced?,automatic?,regions,transcriptModelId?,calibration? header If-Match*,X-MV-Designate-Reader*`|계산 후 T 근거 사진 해시와 참조 확정문 재확인, 지정 헤더 있으면 대조|계산 중 변경 거절, 첫 지정은 현 상태|다른 리더 생성 가능|`ocr_family.py:317`|
|53|`DELETE ocr/region-draft`|내 영역 초안 삭제|`query revision`|초안 DB 사용자·판 확인|변경·만료 거절|판 충돌|`region_drafts.py:117`|
|54|`PUT ocr/region-draft`|내 영역 초안 저장|`revision,draft`|초안 DB 현재 판 또는 없음|변경 거절|판 충돌|`region_drafts.py:104`|
|55|`PUT pass-criterion`|합격에 필요한 근거·예외|`reason,minimumDefects?,allowException?,expectedModelId,expectedRevision,confirmation?,expectedReleaseRevision?,expectedRuleRevision?,expectedRegionRevision? header If-Match?`|T 모델·근거 판, 조건별 규칙·영역·해제 판·확인 문구|바뀌면 재확인 요구|판 변경 시 거절, 그대로면 해제 중복 기록 없음|`designation.py:1771`|
|56|`POST photo-organize/apply`|선택 목록·태그·촬영 정보|`selection,addTags?,removeTags?,lot?,camera?,taken?`|L+DB 선택 번호와 선택 판, 이전 정보 없음|대상 차이 거절 가능, 정보는 현재 행에 적용|태그 집합·입력값 재적용|`photo_tags.py:685`|
|57|`POST photo-organize/assign`|담당자·선택 목록|`query prepareUndo? selection?,person?,undoRevision?`|L+DB 선택·배정 가능 여부, 취소 때 본인·건수·현재 담당|새 배정은 덮음, 판 없는 선택은 남은 사진만, 취소는 일괄 거절 가능|같은 담당도 직전 취소권 소멸, 사용한 취소 거절|`photo_work.py:185`|
|58|`POST photo-organize/csv`|미리 본 CSV|`query apply? file`|L+DB 현 행으로 다시 매칭, 확인 판 없음|현재 대응으로 반영|재적용|`photo_tags.py:766`|
|59|`POST photo-organize/summary`|대상 수·공통값|`selection`|조회 DB 선택 판 대조|대상 차이 거절 또는 새 요약|재조회|`photo_tags.py:623`|
|60|`POST photo-search`|검색 조건·정렬·다음 쪽|`filter?,order?,cursor?,limit?,withIds?,bin?,bins?,syntheticSources?`|조회 DB 현재 목록, 판은 결과로 제공|새 결과|재조회|`photo_tags.py:406`|
|61|`POST photos/delete`|선택 사진과 라벨 또는 중복 짝|`ids,duplicateChecks?,resolveDuplicate? header If-Match*`|L 존재, 중복 정리만 짝 증표 검사|일반 삭제는 새 라벨도 제거, 중복 변경 거절|하나라도 없으면 거절|`routes.py:1709`|
|62|`POST photos/exclude`|선택 사진 또는 조건에 맞는 전체|`ids?,filter?,selectionRevision? header If-Match*`|L 필터면 번호 집합 판 필수, 직접 선택은 선택 사항|번호 집합 변경 거절, 같은 번호는 제외|없음, 복구 뒤에는 다시 제외|`photo_work.py:298`|
|63|`POST photos/excluded/delete`|제외함에서 지울 사진|`ids`|L+DB 제외 번호만, 파일 삭제는 밖|같은 번호로 재제외해도 삭제|없음|`photo_work.py:498`|
|64|`POST photos/move`|선택 사진·도착 칸|`ids,reason?,revisions?,label`|L 모든 사진 판, 목적지는 현 이름|사진 변경 거절, 이름은 생성·재사용 가능|판 충돌|`routes.py:1526`|
|65|`POST photos/move/undo`|옮긴 묶음과 직전 상태|`revisions`|L 본인·판·이름 이력·직전 기록|달라진 사진은 changedSince, 나머지 복구|변경 목록으로 반환|`label_undo.py:94`|
|66|`POST photos/reindex`|재색인 미리보기|`header X-Modu-Photo-Revision?,If-Match*`|L X-Modu-Photo-Revision 있으면 계획 비교, 확정 직전 파일 재검사|차이 거절, 생략하면 현 계획|계획 바뀌면 거절|`routes.py:4255`|
|67|`POST photos/reindex-preview`|재색인 대상 수|`header If-Match*,X-Modu-Photo-Revision*`|L 현재 파일·목록 대조, 계획 판 있으면 비교|웹은 새 계획|재계산|`routes.py:4246`|
|68|`POST photos/restore`|제외함에서 복원할 사진|`ids header If-Match*`|L 제외 번호·중복 확인, 이름 이력 반영|새 제외도 복원, 라벨 판 증가|없음|`photo_work.py:394`|
|69|`POST photos/verify`|보관 파일 무결성|`–`|L 현재 파일과 해시 대조|현재 오류 목록|재검사|`routes.py:4238`|
|70|`DELETE photos/{photo_id}`|한 장과 그 라벨|`header If-Match*`|L 번호 존재, 화면 판 없음|새 라벨 함께 제거|없음|`routes.py:1689`|
|71|`PATCH photos/{photo_id}`|한 장의 분류·부품 키|`reason?,existingLabelOnly?,revision?,groupKey?,label?`|L 분류는 사진 판, 지정 시 기존 이름 존재. 부품 키 단독은 별도 분기|판 차이 거절, 같은 목적지 이름은 통과|판 충돌|`routes.py:1637`|
|72|`PUT photos/{photo_id}/annotation`|사진 위 박스와 확인 여부|`revision,reviewed,boxes`|T 사진 판·종류·좌표·방향|판 충돌, 현 종류 검사|판 충돌|`routes.py:3828`|
|73|`PUT photos/{photo_id}/mask`|사진 위 마스크·획·확인|`revision,reviewed,base?,strokes?,pngBase64?,maskClasses?`|T 사진 판·종류·도형, 지워진 빈 획 확인 제한|판 충돌, 빈 획 미확인|판 충돌|`segmentation.py:192`|
|74|`POST photos/{photo_id}/prelabel/{job_id}/review`|사진별 사전 박스 처리|`action,operationId,photoVersion,revision,proposalId?,certainty?,box?,activeMs?`|L+DB 작업·최신 묶음·원본 해시·판·동작 번호|충돌 거절|같은 사람·동작·내용은 현 상태|`prelabel.py:679`|
|75|`POST photos/{photo_id}/smart-proposal`|점·박스·기존 영역|`positive?,negative?,box?,refineClass?,refine?,tile?`|계산 전후 두 차례 L+DB 사진 판·해시·대기 제안 번호|계산 중 차이 거절|새 제안으로 교체|`smartlabel.py:237`|
|76|`POST photos/{photo_id}/smart-proposal/{proposal_id}`|제안 채택·기각|`action,label?`|T 제안 번호, 채택 시 사진 판·해시·종류|없음 또는 충돌|없음|`smartlabel.py:282`|
|77|`POST prelabel-jobs`|모델·예산·대상|`modelId,budget?,photoIds?`|L+DB 모델 확인, 예산 있으면 보정 검사 및 대상 해시 확보|현 대상 또는 보정 거절|진행 중 거절, 이후 새 작업|`prelabel.py:237`|
|78|`POST queue/reservations/{job_id}/confirm-release`|예약과 점유 근거|`confirm,reason,revision`|작업 판·상태·근거 해시, 해제 전 재검사|바뀌면 거절|해제 후 같은 예약 없음|`queue_reservations.py:254`|
|79|`PUT smallest-defect`|요구되는 최소 픽셀 수|`pixels`|T 범위, 이전 값 없음|덮음|같으면 이력 추가 없음|`smallest_defect.py:205`|
|80|`POST smart-embedding-jobs`|사진 전체 특징 계산|`–`|목록 읽은 뒤 작업 잠금에서 중복 확인|읽은 목록 사용|진행 중 거절, 이후 새 작업|`smartlabel.py:380`|
|81|`POST smart-embedding-jobs/{jid}/cancel`|실행 중 특징 계산|`–`|작업 잠금, 프로젝트·상태|끝났으면 거절|진행 중 같은 신호|`smartlabel.py:425`|
|82|`POST smart-propagation`|기준 마스크·대상·오류 한도|`seeds,target,falsePerPhoto`|후보 저장 T 대상·기준 사진 전체 대조|계산 중 변경 거절|대상에 후보 남아 있으면 거절|`smartlabel_transfer.py:158`|
|83|`POST snapshots`|현재 자료에 붙일 이름과 메모|`name,note?`|L+DB 같은 이름·한도·비어 있음 검사|접수 시 현 목록을 동결|같은 이름 거절|`photo_tags.py:943`|
|84|`DELETE snapshots/{snapshot_id}`|지울 스냅샷|`–`|L+DB 고유 번호|없음|없음|`photo_tags.py:981`|
|85|`POST synthetic`|배경·결함 원본·범위|`photoId,options,seed?,roi?,donorId?,donorClass?`|현 학습 분할·양품·기증 영역 확인 후 파일 따로 생성|부적합 거절, 현 입력 사용|새 미리보기|`synthetic_previews.py:174`|
|86|`POST training`|학습 조건·경고·자료|`advanced?,restoration?,speed?,candidateBudget?,confirmations? header Idempotency-Key?(후보 비교)`|접수 전 경고 확인, 일반 학습 L+DB 작업·조건·선택 키, 자료 판 없음|현 자료 재검사, 준비 중 실패 가능|일반 시작은 키 없이 보내므로 진행 중 거절 또는 새 작업, 키 있으면 계획 대조|`routes.py:2282`|
|87|`POST training/estimate`|조건별 예상 시간|`query validationOnly?,automaticRuns? advanced?,restoration?,speed?`|현 조건과 자료 읽기|현 추정치 또는 거절|재계산|`routes.py:2233`|
|88|`POST training/preflight`|학습 가능 여부|`advanced?,restoration?,speed?`|현 조건·자료 검사, 시작 예약 없음|현 경고·오류|재계산|`routes.py:2180`|
|89|`POST training/search`|후보 묶음·횟수·경고|`maxRuns,candidates?,confirmations? header Idempotency-Key?(웹 전송)`|L+DB 사용자 키와 횟수·자동 여부·수동 후보 확인, 현 입력 검사|키에 다른 계획 거절, 화면 목록 판 없음|같은 키·계획은 기존 작업 가능|`search_jobs.py:172`|
|90|`POST sample-project`|내 예제 열기|`–`|생성 잠금, 소유자별 기존 예제 조회|있으면 기존 것|같은 예제|`sample_project.py:126`|

## B. 다른 탭의 결정과 뒤늦은 요청

위 표에서 같은 사진의 수정(D01), 프로젝트 이름과 내용(D02), 같은 번호의 재제외(D03·D08), 같은 이름의 역할 변경(D04), 같은 이름의 새 문장(D07)을 구분했습니다. 직접 충돌을 만들 때는 먼저 두 번째 탭의 성공 응답을 받은 다음 보류한 요청을 보냈습니다. 여러 사용자의 동시 실행이나 실제 전송 지연을 가정할 필요가 없는 순서입니다. 테스트는 팀 서버의 새 프로젝트 담당자 한 명과 생성한 사진 4장을 씁니다. D11·D13은 `test_acceleration.py:364`의 작은 분류 모델 파일을 만들고 학습 작업의 종료 조회만 완료로 대체했습니다. 모델을 학습하거나 판정을 실행하지 않았습니다.

기존 의도와 비교한 근거는 다음과 같습니다.

- D04의 양품 지정 자체는 `routes.py:509–527,654–660`에서 이름표와 양품 지정 판을 비교합니다. `test_api_v2.py:782`는 사진 판 충돌을 거절합니다. 이동 요청은 사진 판만 가져옵니다. 여기서는 이름을 재사용하거나 기록된 불량을 양품으로 옮기는 예외 절차를 쓰지 않았습니다.
- D01은 `test_api_v2.py:654–668`의 일반 삭제와 같은 요청입니다. 이 테스트는 없는 번호가 끼면 전부 남기는지 봅니다. 중복 정리에는 두 사진과 판을 묶은 별도 검사가 있습니다(`photo_duplicates.py:33,56–92`). D02는 `test_api_v2.py:979`의 작업 중·열려 있는 프로젝트 거절과 다릅니다. D09는 이름 수정 응답을 따로 확인했습니다.
- D03·D08은 `test_v2_photo_work.py:179–216`에서 의도한 번호 보존과 복원 시 판 증가를 이용합니다. `docs/manual/data-organize.md:139–143`에 명시된 영구 삭제 자체는 의도한 동작입니다. 이전 제외의 번호가 새 제외에도 유효한 점을 확인했습니다.
- D05는 `test_smallest_defect_2026_12_24.py:189`의 이력 기록과 별개로 실제 사용되는 값이 바뀝니다. D06은 `test_v2_enhancement.py:36–57`의 정상 해제를 다른 설정으로 교체된 뒤에 보냈습니다.
- D07은 `test_label_names_2026_12_25.py:176`의 같은 이름 복구와 `test_label_quality.py:382–437`의 문장 편집 판 비교·사용 중 삭제 거절을 함께 확인했습니다. 같은 사진을 같은 구분에 여러 번 등록하는 것은 후자에서 한도까지 허용하므로 결함에서 뺐습니다. D10의 슬래시는 `test_api_v2_label_exchange.py:238–244`에서 의도적으로 허용하는 이름입니다.
- D11은 `test_api_v2_lifecycle.py:11–36,100`이 보장하는 메모 충돌 방지와 삭제 후 정리 재시도와 구별했습니다. 실제 최초 삭제 확인 창에는 이름과 모델 번호가 함께 표시됩니다. 운영 중인 모델을 강제로 제거하지 않았습니다.

정렬이 바뀌어도 번호로 전달되는 목록, 검색 대상 수가 같은 채 구성만 바뀌는 경우, 이미 없어진 이름, 완료한 작업의 취소와 키 재사용도 코드로 살폈습니다. 필터 제외는 `photo_tags.py:387–399`에서 번호 집합을 비교하고 이동 취소는 `label_undo.py:99–118`에서 변한 사진을 따로 돌려줍니다. 라벨 과거 이름의 보호 범위는 `label_names.py:292–317`과 `test_label_names_2026_12_25.py:198`을 따랐습니다. 이 대조 사례들은 이번에 별도로 실행하지 않았습니다. 지정된 기존 수리 항목과 두 사람 확인·권한·도우미는 판정에서 제외했습니다.

## C. 두 곳 중 한쪽만 저장되는 경우 열 가지

원본·학습 입력·운영 기준을 되돌리기 어려운 순서와 장애가 여러 프로젝트에 미치는 범위를 고려했습니다. D12·D13·D14는 테스트에서 저장 과정의 한 단계에만 오류를 냈습니다. 나머지는 코드로만 확인했습니다. 실제 디스크 고갈·프로세스 강제 종료·팀 서버 중단은 하지 않았습니다.

|요청|저장 순서와 중단 시 남는 것|알 수 있는 사람과 재시도|
|---|---|---|
|2 프로젝트 삭제| `routes.py:816–827` 폴더 이름을 숨긴 뒤 삭제 기록, 파일 정리 순입니다. `project_removal.py:134` 기록 실패는 로그로 남기고 계속 지웁니다.|정리 실패 시 응답에 complete=false가 있어도 `http/index.ts:722`는 이름과 장수만 돌려줍니다. 숨긴 직후 종료하면 원래 번호로 다시 지울 수 없습니다.|
|1 프로젝트 생성 D12| `routes.py:408–431,450–457` 폴더와 초기 상태를 등록하고 나서 선택한 유형 등을 따로 씁니다.|실패 응답 뒤 목록과 재시도를 함께 확인했습니다. 예제는 `sample_project.py:121–140`에서 마지막에 폴더 이름을 바꾸고 소유자로 재사용합니다.|
|61 사진 삭제| `store.py:423`, `moves.py:18–79` 삭제 예정 기록 뒤 목록을 저장하고 파일을 지웁니다.|목록 확정 전에는 파일 유지, 이후에는 남은 이동 기록으로 삭제를 마칩니다. 다음 접근에서 복구 뒤 같은 번호는 없습니다.|
|63 제외함 영구 삭제 D14| `photo_work.py:502–516` 제외 행부터 확정한 뒤 파일을 지웁니다. 일반 삭제의 이동 기록은 없습니다.|파일을 지울 수 없으면 오류를 받지만 새 목록에는 행이 없습니다. 같은 번호로 재시도해도 파일이 남았습니다.|
|64 분류 이동| `routes.py:1515`, `label_undo.py:50` 직전 상태를 먼저 기억합니다. `moves.py:146–192` 경로 기록 뒤 파일·분할·목록 순입니다.|기록이 남으면 확정된 목록을 기준으로 경로와 분할을 복구합니다. 이동 전 실패는 이전 판으로 다시 시도할 수 있고 성공 뒤에는 판이 달라집니다.|
|11 사진 가져오기| `routes.py:1261–1280`, `import_files.py:39–99` 파일 목록 기록·파일 공개 뒤 사진과 작업·재전송 키를 DB에 확정합니다.|예외 시 공개 파일 회수, 재시작 시 작업 없는 임시 묶음만 회수합니다. 응답만 유실되면 접수 조회 또는 같은 키로 기존 작업을 찾습니다.|
|86 일반 학습| `training_preparation.py:224–272` 입력 DB 복사 뒤 작업·키를 확정하고 실행을 넘깁니다.|스레드 시작 예외는 입력·작업·키를 지웁니다. 강제 종료면 `routes.py:2799`의 이전 준비 작업 복구 대상입니다. 사용자는 작업 상태를 다시 읽습니다.|
|43 재평가| `routes.py:4429–4455` 평가 기록을 확정한 뒤 합격 정책을 다시 맞춥니다.|후속 작업 실패는 이미 저장한 평가를 취소하지 않습니다. 재시도가 새 평가 번호를 만들 수 있습니다. 실제 합격으로 이어지는지는 확인하지 않았습니다.|
|32 모델 삭제| `lifecycle.py:430–460,482–497` 삭제 시각·결과 요약·감사 기록을 같이 확정한 뒤 파일 정리입니다.|정리 실패는 `artifact_cleanup_pending`으로 표시할 수 있습니다. 같은 삭제 시각으로 정리 재시도하며 복원된 다른 상태는 거절합니다. `test_api_v2_lifecycle.py:100`의 의도와 같습니다.|
|35 동등성 확인 D13| `acceleration.py:898–914` 실행 자리를 잡고 첫 기록을 쓴 다음 스레드를 시작합니다.|첫 기록이 실패하면 `_run`의 종료 처리(650–668행)가 실행되지 않습니다. 다시 시작해도 자리 사용 중으로 거절됩니다. 다른 프로젝트도 같은 자리 하나를 씁니다.|

D12에서 `test_api_v2.py:625–635`는 생성 응답과 목록의 검사 유형이 같아야 한다는 근거입니다. `test_project_creation_rule.py:18–24`는 여러 프로젝트를 의도적으로 만들 수 있음을 보입니다. 이번에는 처음 실패한 요청의 흔적까지 목록에 나왔습니다. D13의 동시 실행 제한은 `test_acceleration.py:613–618`의 의도대로입니다. 실행한 작업이 전혀 없는 때도 막혔습니다. D14는 `test_v2_photo_work.py:179–216`과 `photo_work.py:499–500`의 영구 삭제 대상인 파일과 기록을 각각 셌습니다.

## D. 응답 뒤 실제 화면이 취하는 값

브라우저 실행은 하지 않았습니다. 아래 경로는 `web/src/` 기준이고, 저장 도중의 입력과 오류 처리는 호출부와 훅을 읽어 확인했습니다.

- **D15 재현 순서(화면 독해)**. 문자 읽기 결과에서 전사 확인을 열고 ‘영역 1 전사’에 ‘가’를 입력합니다. ‘임시 저장’을 누르고 ‘저장하는 중…’에 같은 칸을 ‘나’로 고칩니다. `screens/reading/ReadingResult.tsx:418–449`에서 막히는 것은 저장 단추뿐입니다. PUT에는 ‘가’와 당시 판이 실립니다. `api/readingHooks.ts:110–129`가 성공 응답을 조회 결과에 넣고 화면이 무조건 `setTexts(null)`을 호출합니다. 386–390행의 우선순위에 따라 ‘가’로 돌아가고 ‘임시 저장했습니다’가 뜹니다. ‘나’는 전송되지 않고 사라집니다. 충돌 때도 395–400행에서 입력을 비우며, 다시 읽기를 시작하자마자 최신 전사를 불러왔다고 표시합니다. `docs/manual/quality.md:140`과 `web/e2e/reading.spec.ts:128–136`은 저장 뒤 확정을 다루며 응답 전에 추가로 입력한 경우는 다루지 않습니다.
- **D01·D04**. `screens/data/ClassificationBoard.tsx:1773–1790`의 삭제 확인 창은 현재 선택 수를 보여 주고 번호만 보냅니다. `api/http/index.ts:1039–1047`은 삭제 뒤 목록을 새로 읽고 `api/hooks.ts:462–471,530`은 그 결과를 넣습니다. 알림 장수는 클릭 때 값입니다. 거절 때는 사유만 보이고 기존 목록이 남습니다. 이동은 `ClassificationBoard.tsx:354,539–578`에서 칸의 양품 여부를 표시하고 사진 판을 수집하지만 목적지 역할은 보내지 않습니다. `api/hooks.ts:497–525`는 성공 시 새 사진 목록을 쓰고 알림은 요청한 칸 이름으로 만듭니다. 프로젝트 갱신은 이름 사용 충돌 등 오류 경로에 있습니다.
- **D02·D09·D12**. `screens/StartScreen.tsx:665–677,760–773,927–944,992–1001`은 목록에 새 이름이 이미 도착하면 삭제 창을 닫습니다. 요청이 먼저 출발하면 그 검사가 닿지 않습니다. 생성·이름 수정 성공은 응답 프로젝트를 쓰고 목록을 다시 읽습니다. 이름 알림은 입력값입니다. 삭제 성공은 응답 이름·장수로 알리며 캐시를 제거합니다. `api/hooks.ts:295–328`은 세 요청 모두 실패만으로 목록을 갱신하지 않습니다.
- **D03·D08·D14**. `screens/data/PhotoWork.tsx:71–92,352–393`은 제외 응답의 번호를 그대로 되돌리기에 쓰고, 영구 삭제 안내 장수는 성공 응답에서 셉니다. `api/organizeHooks.ts:308–359`은 성공해야 목록을 갱신합니다. D14처럼 행이 이미 사라졌는데 오류를 받으면 화면에 예전 행이 남을 수 있습니다.
- **D05**. `screens/access/SmallestDefectCard.tsx:47–64,93–104`와 `api/smallestDefect.ts:64–75`에서 성공하면 입력을 비우고 응답값을 사용합니다. 실패하면 입력과 오류가 남습니다.
- **D06**. `screens/enhancement/RecipeStatus.tsx:63`은 해제 때 null을 보냅니다. `api/http/enhancementHttp.ts:115–124`가 응답과 요청을 비교하고 `api/enhancementHooks.ts:45–64`가 성공하면 응답, 실패하면 재조회한 값을 사용합니다.
- **D07·D10**. `screens/access/DefectBook.tsx:179–205,333–363`은 삭제 성공 시 반환된 책으로 교체하고 실패 시 오류만 표시합니다. 문장 수정은 책 판 충돌일 때만 책을 다시 읽고 입력을 남깁니다. 주소 오류는 이 경로에 들어가지 않습니다.
- **D11**. `screens/train/ModelsPanel.tsx:979–983`과 `ModelDelete.tsx:109–148`에서 확인 문구에는 이름과 번호가 보입니다. 요청은 번호만 보냅니다. 거절 때 이유, 성공 때 완료 문구를 표시합니다. `api/lifecycleHooks.ts:44–57`은 양쪽 모두 학습 목록과 삭제 상태를 다시 읽습니다.
- **D13**. `screens/operation/AccelerationScreen.tsx:136,255–270`에서 시작 오류를 표시합니다. `api/accelerationHooks.ts:14–42`는 성공과 실패 모두 다시 조회합니다. 메모리의 실행 표시가 남은 동안 매초 다시 조회해도 끝나지 않습니다.
- 대조 사례로 `api/regionHooks.ts:18–36`과 `screens/data/RegionSetup.tsx:440–457`은 성공한 검사 영역의 응답을 편집 기준으로 삼고, 판 충돌이면 오류를 표시하며 다시 읽습니다. 모든 화면의 오류별 문구, 실제 네트워크 지연 중 렌더링과 화면 간 전환은 확인하지 않았습니다.

### 같은 상황에서 입력과 응답을 구별하는 곳

- **박스와 마스크**. `api/hooks.ts:584–656,920–951`은 충돌한 사진을 지정해 다시 읽고, 성공하면 서버가 돌려준 박스나 마스크로 교체합니다. `screens/data/useBoxEdits.ts:350–389`는 저장 중 새 편집이 생겼으면 남겨 두고 응답을 다음 저장의 기준으로 씁니다. 종류 이름 변경은 다시 맞출 수 있는지 확인하며, 맞추지 못한 충돌은 다시 보내지 않고 오류를 표시합니다. `screens/data/SegmentationEditor.tsx:335–345,389–407,572–579`는 해당 사진의 거절을 구별하고 저장한 마스크의 판으로 이력을 갱신합니다.
- **제안과 가져오기**. `screens/prelabel/useProposalReview.ts:101–125`는 사진 번호가 같은 제안만 표시하고 재전송용 본문을 보관합니다. `api/prelabelHooks.ts:100–140`은 오래됐거나 이미 결정한 제안을 다시 읽고 성공한 사진의 응답만 넣습니다. `screens/data/LabelExchange.tsx:253–275`와 `api/siteHooks.ts:42–67`은 미리 본 번호로 적용한 결과를 표시하며 취소가 늦었는지도 구분합니다. 거절해도 자료와 학습 계획을 다시 읽습니다.
- **스냅샷과 재색인**. `screens/data/SnapshotPanel.tsx:50–61,175–181`과 `api/organizeHooks.ts:247–263`은 성공한 이름을 응답에서 가져오고 목록을 갱신합니다. 생성 거절 때는 입력을 비우지 않습니다. `screens/admin/StoragePanel.tsx:503–559`와 `api/lifecycleHooks.ts:148–179`는 재색인 전 이름과 계획을 확인하고, 응답한 장수나 오류를 표시합니다. 재색인 거절 때도 목록을 갱신합니다.
- **학습과 취소**. `screens/TrainScreen.tsx:252–255,326–360,502–507`과 `api/hooks.ts:739–754,789–799,1568–1579`는 실제 접수 번호를 진행 화면에 쓰고, 시작 거절 때는 오류와 남은 허용량을 갱신합니다. 후보 탐색은 성공해야 다음 요청 키로 바뀝니다. 취소 완료와 중단 요청 중을 응답으로 구별합니다.
- **모델 설명과 운영 지정**. `screens/train/useModelDescriptions.ts:38–67`과 `api/hooks.ts:1464–1481`은 바꾼 항목의 이전 값만 함께 보내고, 응답 전 새로 쓴 값은 남기며 충돌과 성공 모두 목록을 다시 읽습니다. `screens/operation/DesignateDialog.tsx:233–262,973–977`과 `api/hooks.ts:1505–1527`은 운영 지정 또는 영역 충돌 시 사유를 표시하고 재제출을 막습니다. 성공하면 창을 닫고 지정 이력과 결과를 새로 읽습니다.
- **재평가**. `screens/result/ModelRecord.tsx:198–224`와 `api/hooks.ts:1636–1669`에서 성공하면 응답을 평가 번호별로 넣고 평가되지 않은 항목이 있는지 표시합니다. 거절은 사유가 남고, 양품 지정 변경 오류일 때 프로젝트·결과·영역을 다시 읽습니다. 평가 기록을 쓴 뒤 다른 단계에서 실패했다면 이 훅이 오류만으로 새 평가 기록까지 읽지는 않습니다.

## 실행 근거와 남은 범위

개발 서버의 mvr에서 새 파일 한 개만 한 번에 pytest 한 프로세스로 실행했습니다. 서버 경로와 프로젝트별 임시 번호는 싣지 않았습니다. 아래 부하는 각 실행을 시작할 때 공용 개발 서버가 알린 값입니다.

|실행|시작 시 부하|통과|건너뜀|예상 실패|실패|
|---|---:|---:|---:|---:|---:|
|mvr 초벌 D01~D06, `--runxfail`|23.17|0|0|0|7|
|mvr 전체 파일, `xfail(strict=True)`|20.41|0|0|15|0|
|mvr 전체 파일, `--runxfail`|27.77|0|0|0|15|

초벌 7건은 아래 D01~D06과 같습니다. D01은 한 장과 두 장으로 나눴습니다. 마지막 실행에서 모두 준비 단계를 지나 각 테스트의 마지막 검증문에서 AssertionError가 났습니다. D15는 화면 사례라 이 수에 들지 않습니다. 앞서 기본 실행 파일 이름을 찾지 못한 한 번과 병렬 실행 옵션을 받지 못한 한 번은 모두 수집 전 종료로 위 실행 수에 포함하지 않았습니다. 이후 프로젝트 환경의 인터프리터에서 병렬 옵션 없이 실행했습니다.

|문제|실패한 pytest 항목|새 파일의 실패 행|
|---|---|---:|
|D01|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_removal_after_relabel[1]`|39|
|D01|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_removal_after_relabel[2]`|39|
|D02|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_delete_renamed_project`|52|
|D03|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_purge_a_new_exclusion`|69|
|D04|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_destination_is_now_good`|86|
|D05|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_delayed_defect_size`|98|
|D06|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_clear_replaced_recipe`|112|
|D07|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_delete_revised_orphan`|133|
|D08|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_undo_old_exclusion`|148|
|D09|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_delayed_project_name`|159|
|D10|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_class_name_with_slash`|175|
|D11|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_remove_renamed_model`|207|
|D12|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_interrupted_create_then_retry`|235|
|D13|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_check_receipt_write_failure`|261|
|D14|`backend/tests/test_crosscheck_writes_data_2026_12_29.py::test_purge_unlink_failure`|291|

실행한 pytest와 mvr는 모두 종료했습니다. 개발 서버에서 이 파일을 실행 중인 pytest 프로세스가 남지 않은 것을 확인했고, 별도로 띄운 서버·학습·브라우저는 없습니다. mvr의 개발용 작업 폴더와 임시 폴더도 삭제했습니다. 코드나 기존 테스트를 바꾸지 않았고, 기존 테스트 본문은 의도와 도우미를 확인하는 데만 썼습니다. 백엔드 전체, 웹 자동화, GPU, 외부 실행 환경, 실제 설비와 검사 결과는 확인하지 않았습니다. 표의 나머지 경로는 요청별 코드 대조이므로 실행 통과 수에 들어가지 않습니다.
