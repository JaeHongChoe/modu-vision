# 검사·라인·운영·서버 쓰기 요청 대조
**판정 · 현재 상태로는 안전하지 않다.**
같은 관리자의 이전 탭이 방금 확인한 불량을 해제했다. 이 경로에서 자동 합격까지 이어졌다는 증거는 없다.

근거 줄은 검토한 커밋 기준이다. MAJOR 9건, MEDIUM 5건이다. W01–W13은 개발 서버에서 아래 시험 파일로 확인했다. W14는 화면에서 누르는 순서와 요청을 코드로 대조했다. 같은 계정의 두 탭에서 먼저 보낸 요청의 답이 끊긴 뒤 동일한 내용을 다시 보낸 경우도 포함한다. 서비스가 저절로 재전송한다는 가정은 하지 않았다.

|번호|심각도|위치|조건|실제 결과|기대 결과|확인|
|---|---|---|---|---|---|---|
|W01|MAJOR|inspection.py:3860–3878|같은 미판정 영역을 두 탭에서 열고 불량 확인 뒤 이전 탭에서 해제|200, 해제로 바뀌고 유효한 불량 표시도 사라짐|새 불량 확인을 보여 주고 거절|영역 재조회|
|W10|MAJOR|inspection_folders.py:286–306,1132|처음 등록할 출력 경로에 작업자가 쓴 동명 문서가 있음|201, 문서를 서버 표식으로 교체|기존 파일을 보존하고 충돌 안내|등록 전후 바이트 대조|
|W09|MAJOR|inspection.py:2098–2126|일시 정지 후 재개하고 다시 정지한 사이 첫 재개가 재도착|200, 새 정지도 풀려 running|두 번째 정지를 유지|검사 상태 조회|
|W05|MAJOR|server_care.py:506–529|사본 자동 삭제를 끈 뒤 예전 7일 요청 재도착|200, 7일 자동 삭제가 다시 켜짐|해제 상태 유지|설정 GET|
|W04|MAJOR|server_care.py:420–430|백업 3개에서 14개로 늘린 뒤 3개 요청 재도착|200, 다시 3개|14개 유지|백업 제어 GET|
|W03|MAJOR|upgrade_comparisons.py:281–298|기존 기준 검사 해제 뒤 다른 검사를 고정하고 앞선 해제 재전송|200, 새 고정도 사라짐|새로 고정한 검사 유지|기준 목록 GET|
|W06|MAJOR|shared_accounts.py:624–638|표시 이름을 고친 뒤 정정 전 요청 재도착|200, 옛 이름으로 회귀|새 표시 이름 유지|사용자 목록 GET|
|W11|MAJOR|inspection_folders.py:1031–1040,1179–1211|확인 파일이 사라진 폴더를 대조한 직후 실제 폴더가 바뀜|200, 같은 등록 ID와 판으로 다른 폴더에 표식 발급|확인받은 디렉터리 변경 시 거절|표식 경로 확인|
|W07|MAJOR|field_learning.py:809–839, splits.py:65–88|반입 후 후보 기록 실패, 재시도 후 동일 부품의 다른 사진 전송|507 후 재시도 200, 같은 부품이 두 그룹으로 갈림|처음부터 성공했을 때처럼 한 그룹|분할 함수 호출|
|W08|MEDIUM|RunLifecycle.tsx:136–173, lifecycle.py:610–648|삭제 대화상자에서 재검 0장, 다른 탭에서 판정 취소로 1장|200, 재검 경고를 다시 띄우지 않고 검사 자료 삭제|달라진 재검 수를 보고 다시 확인|검사·삭제 시각 조회|
|W02|MEDIUM|line_inference.py:199–225, line_keys.py:222–234|첫 오류를 해제하고 다른 오류가 발생한 뒤 옛 재개 재도착|200, 운영 현황의 새 오류도 사라짐|현재 오류 유지|stopReason 조회|
|W12|MEDIUM|operations_status.py:780–791|사본 조치 원장 저장 뒤 프로젝트 쓰기 실패|507 뒤 재시도 409. 미조치 0건, 원장 메모 유지, 프로젝트 감사 누락|두 기록 모두 일치|원장·프로젝트 대조|
|W13|MEDIUM|upgrade_comparisons.py:256–264, upgrade_comparison.py:751–774|업데이트 차단 해제 승인 직후 계정 감사 쓰기 실패|507에도 승인 유효, 재시도 409|실패로 답한 승인으로 차단을 풀지 않고 감사 결과와 일치|다음 비교의 승인 조회|
|W14|MEDIUM|messages.review.ts:53–59, LineReview.tsx:230–250,446–490|사진 없는 라인 재검에 확인 메모를 쓰고 불합격 확정|기록·CSV에 남는다는 안내와 달리 메모를 보내지 않음|불합격 때 메모가 남지 않음을 명시|화면·요청 읽기|

## A. 화면에서 본 값과 서버에서 비교한 값

기준은 `533d906863`이다. 임시 스크립트로 `web/src/api/generated.ts`의 네 쓰기 메서드를 순서대로 읽고 body 형식을 같은 파일의 필드로 풀었다. query와 header도 따로 읽었다. 계정은 `team_server.py`의 데코레이터와 본문 형식을 읽었다. 생성 명세에 없는 헤더와 폼·열람 정보는 HTTP 호출부와 서버에서 보충했다. v2 70개, 계정 8개다. 실행하지 않은 행은 코드만으로 확인했다(by reading only). 실제 장비·외부 발송·백업에 영향을 주는 실행은 제외했다.

- 숫자는 183개 중 순번, s는 계정 경로의 줄이다. 서버·도우미는 `/api/v2/`, 나머지 프로젝트 요청은 `/api/v2/projects/{project_id}/` 뒤에 붙인다. 계정은 그대로 쓴다. 근거는 기본적으로 `backend/api/v2/<파일>.py`다. 계정 저장은 `backend/engine/shared_accounts.py`, 도우미·사전 학습·업데이트 승인과 팀 서버는 `backend/` 아래다.
- q는 질의, ?는 생략 가능, —는 본문 없음이다. H는 웹의 추가 헤더다. I는 `If-Match`다. A·M·Q·W·K·F는 순서대로 `X-Modu-`에 Assistant-Settings, Mail, Queue, Webhook, Line-Key, Folder를 붙이고 `-Revision`으로 끝난다. R·G는 `X-Modu-Retention-Previous`, `X-Modu-Gpu-Previous`다. 일부 서버는 구버전 요청에서 이 값을 생략할 수 있다.
- 팀 웹의 공통 로그인 쿠키·Origin·X-CSRF-Token과 시간대·내용 형식은 반복하지 않았다. 로그인과 현 세션만 종료하는 경우에는 CSRF 검사를 생략한다. 설비 전용 77·78은 라인 키를 쓴다. multipart는 파일 폼, binary는 application/octet-stream이다. 거절은 대개 이유만 주므로 최신값 표시는 D에서 따로 확인했다.

|요청|화면 또는 설비의 근거|보낸 값|쓰기와 비교 시점·근거|그사이 바뀌면|같은 요청 재도착|
|---|---|---|---|---|---|
|`6 PUT assistant/settings`|공급자·주소·키 재사용·한도|`key?,model?,provider?,local_url?,local_model?,local_key?,reuse_local_key?,local_ca?,allow_filenames?,steps?,tokens?,seconds? H:A`|설정 DB 즉시 트랜잭션에서 설정과 키의 판 비교 `assistant/api:357`|412 다시 읽기|판 변경 시 412|
|`7 DELETE assistant/settings/key`|지울 공급자의 키|`q:provider? H:A`|같은 DB에서 판 비교 후 해당 키 삭제 `assistant/api:406`|412|판 변경 시 412|
|`8 POST assistant/settings/test`|저장한 연결|`— H:A`|외부 요청 전후 판 비교, 통신은 잠금 밖 `assistant/api:294`|거절, 전송은 이미 가능|다시 통신|
|`13 POST assistant/uploads`|용도·대상·선택 파일|`q:purpose,project? files H:multipart`|폼과 용도 검사 후 새 식별자, 이전 업로드와 비교 안 함 `assistant/api:421`|새로 접수|별도 식별자|
|`20 PUT alert-mail`|수신자와 발송 대기 건|`recipients H:M,Q`|원장 쓰기 중 주소·대기 판 확인 후 교체·해제 `alert_mail:569`|412 또는 대기 변경 거절|판 다르면 거절|
|`21 POST alert-mail/failures/{delivery_id}/retry`|실패한 메일|`—`|원장에서 실패 번호와 현재 수신 설정 확인 후 대기로 이동 `alert_mail:612`|없으면 404, 주소 변경은 현재 설정|대기 중 404, 재실패하면 또 이동|
|`22 POST alert-mail/test`|수신자|`— H:M`|원장 안에서 주소 판·활성 확인 `alert_mail:597`|412 또는 꺼짐 409|새 발송 건|
|`23 PUT decision-webhook`|통보 주소·서명 키·대기 건|`url H:W,Q`|원장 안에서 두 판 확인, 주소 저장 시 키 교체 `decision_records:2061`|판 변경 거절|이전 판 거절|
|`24 POST decision-webhook/test`|시험할 통보 주소|`— H:W`|원장 안에서 판·활성 확인 `decision_records:2048`|412 또는 꺼짐 409|새 발송 건|
|`29 PUT drift/thresholds`|세 허용 범위|`reviewRate?,passToFailRate?,inputRelativeChange?,revision?`|프로젝트 트랜잭션에서 현재 판 비교, 바뀐 값만 반영 `drift:239`|409 최신값 확인|변경 뒤 409, 같은 값 유지|
|`30 POST drift/watch/reference`|운영 모델의 비교 기준|`—`|요청 도착 때 모델로 계산 후 쓰기 중 모델 재확인 `drift:516`|계산 중 교체 409, 도착 전 교체는 새 모델|재계산|
|`31 POST drift/watch/release`|현재 보류·해제 사유|`holdId,note`|쓰기 중 운영 모델과 보류 ID 확인 `drift:499`|다른 보류 거절|이미 해제 거절|
|`32 PUT drift/watch/settings`|자동 보류 단계|`holdAt,revision?`|쓰기 중 현재 판 비교 `drift:487`|409 최신값 확인|변경 뒤 409|
|`36 PUT evaluation-sheet-capacity`|교대 시간·재검 수|`shiftHours?,reviewsPerShift?,expected`|프로젝트 트랜잭션에서 이전 값 전체 비교 `evaluation_sheets:1064`|409 새 값 확인|변경 뒤 409|
|`37 POST evaluation-sheets`|기간·모델·기준·한도·결론|`firstDay?,lastDay?,expected`|모델·기준·고정 시점·한도·선언·목표·중지·복원 등 expected를 계산 전후 및 등록 중 확인, 사진과 판정은 다시 집계 `evaluation_sheets:1017`|조건 변경 409, 기록 증감은 반영|별도 번호와 파일|
|`38 POST evaluation-sheets/{sheet_id}/reports`|저장한 평가표|`—`|등록 번호·파일 해시 확인 후 별도 작업 제출 `evaluation_sheets:1101`|누락·손상 거절|새 작업 또는 바쁨|
|`39 POST field/candidates`|현장 사진·판정·후보 표시|`decisionId,flagged?,decisionRevision?`|판·원본 확인 후 프로젝트 잠금 안에서 판정·고정셋 재확인, 사진 반입과 후보 기록 별도 `field_learning:764`|변경 409, 후보 제안은 현 이름 사용|직전 동일 사건 합침, 중간 실패는 C|
|`40 POST field/compare/{model_id}`|후보와 운영 모델·고정 사진|`—`|현재 운영 모델·정답으로 계산, 저장 트랜잭션에서 재검사 `field_learning:1160`|작업 중 변경 거절, 시작 전 변경은 반영|유효 결과 재사용|
|`41 POST field/holdout`|고정할 판정 목록|`decisionIds,decisionRevisions?`|팀은 각 판 필요, 프로젝트 트랜잭션에서 미고정·원본·정답·중복 재검사 `field_learning:970`|409 대상 표시|이미 고정 409|
|`44 POST inference-keys`|신규 라인명과 감시|`name,monitor?`|키 DB에 새 ID 발급, 요청 식별값 없음 `line_keys:149`|현재 이름 형식만 검사|같은 이름에 새 번호 발급|
|`45 DELETE inference-keys/{kid}`|회수할 키·이름·감시|`— H:K`|키 DB 쓰기 중 프로젝트·ID·미회수·판 비교 `line_keys:237`|412 새로 확인|회수 뒤 412|
|`46 PUT inference-keys/{kid}`|키 이름·감시 변경|`name,monitor? H:K`|같은 키 DB 즉시 트랜잭션에서 판 확인 `line_keys:200`|412|판 변경 뒤 412|
|`47 POST inference-keys/{kid}/resume`|중지된 라인의 오류|`—`|도착 시 오류 번호를 읽고 모델 점검, 프로젝트 잠금과 키 DB에서 점검 중 변화 확인 `line_inference:199`|도착 전 새 오류는 지움, 이후 오류 409|다시 재개·시각 갱신|
|`49 DELETE inspections/{jid}`|보관 검사와 삭제·잔여 정리|`q:cleanupOf?`|프로젝트 잠금에서 보관·고정셋, 정리는 삭제시각까지 확인, 판정의 이전 판은 확인 안 함 `lifecycle:591`|미보관·고정셋 거절, 최신 요약으로 삭제|남은 파일 정리|
|`50 POST inspections/{jid}/archive`|완료한 검사|`—`|프로젝트 잠금에서 활성 여부 확인 후 최초 보관만 기록 `lifecycle:572`|진행 중 409|기존 보관 반환|
|`51 POST inspections/{jid}/cancel`|진행 중인 검사|`—`|작업 잠금에서 현재 단계별 중지·취소 `inspection:2715`|이미 끝나면 현 상태|현 상태|
|`52 POST inspections/{jid}/copy`|판정별 사진 수·출력 폴더|`folder,bundleId?`|종료·재검토·출력 표식 확인, 게시 직전 복사 계획 재비교, 화면 시점 판 없음 `inspection:4227`|작업 전 변경은 현재 판정, 도중 변경은 게시 방지|새 사본 폴더 가능|
|`53 DELETE inspections/{jid}/photos/{pid}/decision`|내 마지막 판정과 취소 종류|`q:revision,policyRevision,records?`|프로젝트 잠금과 검사 DB에서 행·정책·취소 종류 확인 `inspection:3972`|409 재조회|이전 판 409|
|`54 POST inspections/{jid}/photos/{pid}/decision`|사진·이전 판정·모델 기준|`override?,decision,revision?,policyRevision?,closureReason?,visibleMs?,seen?`|같은 잠금과 DB에서 행·정책·번복·열람 확인, 웹은 두 판 전송 `inspection:3697`|409 최신 결과 확인|이전 판 409|
|`55 POST inspections/{jid}/photos/{pid}/handled`|사진 없는 처리 오류·조치 내용|`note`|검사 쓰기 중 사진 없음과 미처리 확인 `inspection:3949`|사진 있으면 422, 기처리 409|기처리 409|
|`56 PUT inspections/{jid}/photos/{pid}/regions/{index}/decision`|검출 위치와 내 기존 답|`decision,evidenceHash`|검사 쓰기 중 순번·근거 해시 확인, 앞선 답은 비교 안 함 `inspection:3846`|근거 변경 409, 답만 바뀌면 저장|다시 기록|
|`58 POST inspections/{jid}/reports`|완료 검사 결과|`—`|프로젝트 잠금에서 작업 제출, 발행 시 판정 재확인·재작성 `reports:105`|진행 중 409, 최신 결과 발행|새 작업 또는 바쁨|
|`59 POST inspections/{jid}/watch/{action}`|실시간 검사·멈춘 이유|`—`|작업 잠금에서 활성 상태 확인, 복원 재개는 경로 확인, 중지 사건 비교 없음 `inspection:2095`|종료 409, 새 중지도 재개 가능|재개 시 오류 삭제·시각 갱신|
|`77 POST line-answers/not-delivered`|설비가 못 받은 합격 응답|`requestKey,decisionId,reason`|프로젝트 잠금과 원장에서 요청 키·라인·판정 ID·기록 확인 후 철회 `line_inference:1286`|불일치 409, 미확정 503|비합격 유지|
|`78 POST line-commissioning`|설비의 시운전 구간|`run,seconds`|원장 즉시 쓰기에서 실행 번호·키·기한 비교 `line_commissioning:72`|다른 시운전 409|연장 또는 닫힘 유지|
|`79 PUT line-decisions/{decision_id}/confirmation`|라인 사진 또는 실물·판정·메모|`expectedClaim?,revision,verdict,partChecked?,note?,visibleMs?,seen?`|프로젝트 잠금과 원장에서 판정 이력 길이·사진 근거·열람 확인 `line_inference:1677`|판 변경 409, 불합격에서 보내고도 저장 안 된 입력은 notStored|이전 판 409|
|`81 PUT line-originals/settings`|보관 일수·용량·합격 보관|`days,gigabytes?,passes?,passDays?,passGigabytes?,expected?`|프로젝트 트랜잭션에서 expected와 설정 전체 비교 `line_originals:1383`|409 다시 확인|변경 뒤 409|
|`98 POST models/{model_id}/inspections/folder`|모델·기준·입력 폴더|`folder,bundleId? H:I`|프로젝트 잠금에서 정책 판 고정, 접수는 별도 잠금, 입력은 이름으로 열고 번호 저장 `inspection:1967`|기준 변경 409, 이름 재사용은 별도 수정 중|새 검사|
|`99 POST models/{model_id}/inspections/upload`|모델·기준·선택 파일|`files q:bundleId? H:I,multipart`|같은 판 확인 뒤 사진 준비, 별도 잠금에서 작업 등록 `inspection:1852`|기준 변경 409, 빈 목록 422|새 검사|
|`100 POST models/{model_id}/inspections/watch`|운영 모델·감시 및 출력 조건|`folder,publication?,quietSeconds?,maxAttempts?,temporaryPattern?,copyTo?,expectedIntervalSeconds? H:I`|판·운영 지정 확인, 마지막 등록 시 입력 중복 확인 `inspection:2042`|기준·중복 거절, 이름 재사용은 별도 수정 중|같은 입력 점유 시 거절|
|`111 POST operations-status/alerts/{delivery_id}/retry`|실패한 통보|`—`|원장에서 번호·현재 주소 확인 후 대기로 이동 `operations_status:844`|없으면 404, 주소 판 없음|대기 중 404, 재실패 시 이동|
|`112 POST operations-status/ledger-loss/acknowledge`|기록 유실 시점·주소 유무|`foundAt,hadAddress,missingSince?`|프로젝트·표식 잠금에서 유실 내용 전체 비교, 감사 후 해제 `operations_status:794`|409 현황 확인|해제 뒤 409|
|`113 POST operations-status/pass-copies/acknowledge`|남은 합격 사본과 조치|`items,note,removed?`|원장 안에서 검사·사진·게시·발견 번호와 처리 가능 상태 확인, 프로젝트 감사 별도 `live_copies:5525`|409 또는 꺼냄 필요 422|기처리 409|
|`114 PUT operations-status/pass-criterion`|운영 모델과 합격 조건|`reason,minimumDefects?,allowException?,expectedModelId,expectedRevision,confirmation?,expectedReleaseRevision?,expectedRuleRevision?,expectedRegionRevision? H:I`|프로젝트 잠금에서 모델·기준 판, 해당 시 승인·배포·규칙·영역 판 확인 `designation:1779`|변경 거절|판 변경 뒤 거절|
|`115 POST operations-status/upgrade-notices/acknowledge`|변경 공지와 읽지 못한 알림|`items?`|프로젝트에서 세 일반 공지 일괄 제거, 원장은 경로·번호·발견시각 일치분만 `operations_status:822`|일반 공지는 새 것도 제거, 원장 불일치는 남김|새 공지 없으면 0|
|`140 PUT restored-state`|마지막 복원 시점|`restoreId`|프로젝트 트랜잭션에서 복원 ID 비교 `restored_state:88`|409 새 시각 확인|기존 확인 반환|
|`141 PUT retention`|최근 모델 보관 수|`keepRecentModels? H:R`|프로젝트 트랜잭션에서 이전 값 비교 `lifecycle:527`|409 다시 확인|변경 뒤 409|
|`160 PUT unnumbered-parts`|번호 없는 한 장당 한 부품 선언|`onePhotoPerPart,expectedAt`|프로젝트 트랜잭션에서 선언 시각 비교 `unnumbered_parts:61`|409 새 내용 확인|변경 뒤 409|
|`161 PUT upgrade-reference`|고정 검사·최근 자료로 전환|`runId?`|운영 프로젝트 확인 후 고정 잠금에서 새 검사 크기·원본 확인, 이전 고정값 없음 `upgrade_comparisons:267`|불가한 검사 409, 기존 지정 교체·해제 가능|시각 재기록 또는 해제 유지|
|`163 DELETE server/backups/drill`|복원 점검 취소|`—`|현재 실행을 취소, 점검 ID 없음 `backup_drill:175` `server_care:447`|대상이 끝나면 거절 또는 다음 점검에 적용|그때 실행에 적용|
|`164 POST server/backups/drill`|백업으로 복원 점검|`password`|재인증·정비 잠금·진행 여부, 실행 시 자료 선택 `server_care:433`|불가 시 거절, 자료 교체는 현 자료|진행 중 거절, 종료 후 새 작업|
|`165 PUT server/backups/keep`|백업 보관 개수|`password,count`|재인증·이 설치의 예약 확인, 이전 수 비교 없이 설정 저장 `server_care:420`|예약 설정 이상 409, 다른 수 덮음|같은 수 재저장·감사|
|`166 POST server/backups/start`|즉시 백업·중단될 작업|`password,acceptInterruption?`|재인증·예약·현재 작업 확인 후 별도 서비스 시작, 동의는 참거짓 `server_care:399`|미동의 409, 동의 뒤 추가 작업 포함 가능|실행 상태에 따름|
|`167 POST server/copy-reports/confirm`|출력 폴더와 대량 삭제 장수|`password?,name,count`|등록 DB 이름 조회 후 별도 사본 DB에서 현재 질문 수 확인 `server_care:554`|수 변경 409, 동수 목록 비교 안 함|질문 남으면 다시 승인 가능|
|`168 PUT server/copy-retention`|기한·기존 사본 포함 수|`password,days,includeEarlier?,earlierCopies?,countedAt?`|재인증·해당 시 집계 시각과 수 재확인, 별도 설정 쓰기, 이전 일수 없음 `server_care:506`|수 변경 거절, 일수 덮음 가능|같은 기한이면 범위 유지 또는 수 재확인|
|`169 PUT server/gpus/settings`|허용 GPU와 동시 작업 수|`allowedGpuIndices,maxConcurrentJobs H:G`|공유 DB 즉시 쓰기에서 저장한 두 값 비교 `routes:4217`|409 다시 확인|변경 뒤 409|
|`170 POST server/inspection-folders`|등록 이름과 입출력 경로|`name,outputName?,input,output?`|경로 확인 후 등록 DB에서 중복·허용 상태 확인, 표식 별도 `inspection_folders:1110`|충돌 거절|중복 거절|
|`171 POST server/inspection-folders/roots`|허용 경로 순서·대기 항목|`path,orderRevision?,pendingId?,password?`|등록 DB에서 목록 판·대기 ID 확인, 경로 검사 뒤 판 재검사 `inspection_folders:1296`|409 또는 대기 없음 404|이전 판 거절|
|`172 DELETE server/inspection-folders/roots/{identifier}`|지울 허용 경로|`—`|등록 DB에서 ID·사용 폴더·진행 중 조회 확인 `inspection_folders:1328`|사용 중 409 또는 없음 404|404|
|`173 DELETE server/inspection-folders/{identifier}`|등록 해제와 미회수 사본|`— H:F`|사본 조회 후 등록 DB에서 행·판·사용 여부·남은 사본 확인 `inspection_folders:1222`|변경·잔여 거절|404|
|`174 PATCH server/inspection-folders/{identifier}`|등록 이름과 출력 표시명|`name,outputName? H:F`|등록 DB에서 ID·이전 판·사용·충돌 확인 `inspection_folders:1156`|409|변경 뒤 거절|
|`175 POST server/inspection-folders/{identifier}/confirm-output`|출력 폴더 표식 확인|`— H:F`|등록 판 확인, 열린 폴더의 타 표식 거절, 표식 쓴 뒤 등록 행 재확인 `inspection_folders:1179`|타 표식·등록 변경 409, 목록에 보인 실제 폴더와 대조 안 함|같은 표식 확인|
|`176 POST server/inspection-folders/{identifier}/release`|직접 처리한 사본 목록|`password?,statement,copies H:F`|재인증, 해제 직전 등록 행·판과 별도 조회한 사본 목록 비교 `inspection_folders:1274`|목록 바뀌면 거절|404|
|`177 DELETE server/pretrained/uploads/{upload_id}`|중단한 업로드|`—`|업로드 잠금에서 ID·세션 확인 후 제거 `pretrained_registry:338`|없으면 거절|없음 거절|
|`178 PUT server/pretrained/uploads/{upload_id}`|이어 쓸 위치와 조각|`Blob q:offset H:binary`|업로드 잠금에서 수신 바이트·크기 확인 `pretrained_registry:280`|위치 거절, 수신량 표시|같은 위치 거절|
|`179 POST server/pretrained/uploads/{upload_id}/complete`|받은 파일·승인 문구|`licenceNote,ifUnapproved?`|업로드 및 승인 잠금에서 길이·전체 해시·미승인 확인 후 교체 `pretrained_registry:345`|불완전·승인 충돌 거절, 해시 오류 파일 정리|세션 소멸|
|`180 POST server/pretrained/{recipe}/approval`|설치 파일·승인 문구|`licenceNote,ifUnapproved?`|승인 잠금에서 전체 해시·미승인 확인 `pretrained_registry:170`|409|웹은 기승인 거절|
|`181 POST server/pretrained/{recipe}/uploads`|방식·파일명·크기|`fileName,sizeBytes`|방식·크기·공간 확인, 새 ID 폴더 `pretrained_registry:253`|용량 부족 거절, 기존과 무관|별도 세션|
|`182 POST server/upgrade-comparisons/{report_id}/approval`|전환 차단 보고서와 사유|`reason,password?`|재인증 후 고정 잠금에서 보고서 ID·차단·미승인 확인, 계정 감사 별도 `upgrade_comparison:751`|비차단·승인됨 409|409|
|`183 POST server/upgrade-readiness/check`|업데이트 전 점검|`—`|시작 시 실행 버전·진행 여부 확인 `server_care:613`|이미 실행 409, 최신 버전 기준|종료 후 새 작업|
|`s599 POST /api/session/login`|입력한 계정과 암호|`username,password`|계정 DB에서 로그인 가능 여부 확인 후 세션 생성 `team_server:599`|인증 거절|새 세션 가능|
|`s652 POST /api/session/activity`|현재 로그인 유지|`—`|계정 DB에서 현재 세션 활동 갱신 `team_server:652`|만료 시 인증 거절|기한 다시 갱신|
|`s658 POST /api/session/renew`|현재 로그인 연장|`password`|암호 확인 뒤 계정 DB에서 세션 재확인·교체 `shared_accounts:398`|기존 세션 종료 시 거절|옛 쿠키 거절|
|`s667 POST /api/session/password`|내 현재·새 암호|`current_password,new_password`|현재 암호 먼저 검사 후 계정 DB에서 세션 확인·저장, 같은 세션의 암호 판 없음 `shared_accounts:385`|순차 변경은 옛 암호 거절, 동시 검증 뒤 덮을 여지|옛 암호 거절|
|`s683 POST /api/session/logout`|현재 또는 모든 로그인|`q:everywhere?`|세션 토큰 또는 사용자별 폐기, 브라우저 쿠키 제거 `team_server:683`|그 시점 로그인에 적용|기존 쿠키로 재요청 시 401|
|`s706 POST /api/session/users`|계정·표시 이름·프로젝트 목록|`username,password,administrator?,display_name?,projectReview?,projectRoles?,projectRoleIndices?`|배정 예약 후 목록 잠금에서 검토값과 계정 DB 중복 확인, 거절 시 예약 해제 `team_server:706`|목록 변경·중복 거절|중복 거절|
|`s740 PATCH /api/session/users/{identifier}`|대상 표시 이름·활성 여부|`disabled?,display_name?`|계정 DB에서 ID·마지막 관리자 등 검사, 이전 표시값 없음 `shared_accounts:624`|대상 없으면 거절, 최신 변경 덮음|다시 저장·감사|
|`s752 PUT /api/session/users/{identifier}/password`|대상 계정·임시 암호|`password`|계정 DB에서 ID 확인, 암호 교체와 세션 종료, 이전 판 없음 `shared_accounts:661`|대상 없으면 거절, 직전 암호 덮음|다시 초기화|

## B. 요청이 늦게 도착한 경우

두 탭은 같은 관리자의 세션을 공유한다. 한 탭에서 확인한 값을 보낸 뒤 다른 탭에서 변경하고, 앞선 요청 본문을 다시 보냈다. 응답의 성공 표시만 보지 않고 저장된 값을 다시 읽었다. W01은 두 탭의 답이 처음부터 서로 다른 경우다. W07·W12·W13의 순서는 C에 적었다.

1. **W01** 검출 사진 한 장의 미판정 영역을 두 번 열었다. 첫 탭에서 불량 확인을 저장하고 조회해 `confirm`을 확인했다. 뒤 탭이 같은 영역의 처음 해시로 해제하자 `dismiss`, `defectStands=false`가 됐다. `CarryPanel.tsx:227–261`에서 미판정일 때 두 단추가 모두 열린다. 같은 사람이 새 상태를 보고 해제하는 것은 허용된 동작이다. `inspection.py:3879`의 주석처럼 해제로 합격이 되살아나는 것은 아니다. 여기서 잃은 것은 현재 유효한 불량 확인이다.
2. **W10·W11** `docs/manual/administrator.md:204–210`은 복사 폴더의 확인 파일을 넣고, 연결이 끊겼으면 관리자가 경로를 대조하도록 한다. 최초 등록 전부터 있던 같은 이름의 사용자 문서까지 교체한다는 안내는 없다. W10은 `modu-vision-folder.txt`에 인수인계 문장을 넣고 처음 등록했다. 기존 파일에 서버 ID가 없고 링크 생성이 실패하면 이름 변경으로 교체한다. W11은 등록한 폴더의 확인 파일이 사라져 목록에 missing이 나온 뒤, 원래 폴더를 옆으로 옮기고 같은 위치에 빈 폴더를 만들었다. 표시된 ID·판 그대로 확인을 보냈다. `test_copy_folder_mark_2026_12_24.py:133–159`는 같은 폴더의 표식 복구와 다른 ID 차단을 시험한다. 여기서는 다른 폴더에 표식이 전혀 없다. 등록명과 등록 행은 한 번도 바꾸지 않았다.
3. **W09·W02** 실시간 검사에서 일시 정지 → 재개 → 일시 정지 후 처음 재개를 다시 보냈다. `WatchPanel.tsx:22–62`는 정지할 때마다 같은 주소를 보낸다. `test_operations_stage2.py:298`에서 의도적으로 멈춘 상태를 구별한다. 라인 키에서는 첫 오류를 지운 뒤 다른 오류를 기록하고 첫 재개를 다시 보냈다. `test_line_prerequisites_2026_12_22.py:785–809`가 막는 것은 모델 점검 **도중** 발생한 오류다. 요청 **도착 전** 새 오류는 그 요청이 본 것으로 처리한다. `docs/manual/administrator.md:409–411`대로 원인을 해결한 뒤 재개했는지를 확인할 기회가 없어진다. 장비가 실제 합격을 받았다고 판단하지 않았다.
4. **W05·W04** 출력 사본 30일 → 7일 → 0일(끄기) 뒤 7일 요청을 다시 보냈다. 기존 사본 포함은 선택하지 않았다. 백업은 5개 → 3개 → 14개 뒤 3개 요청을 다시 보냈다. 두 요청 모두 재인증은 성공했다. `test_server_care_2026_12_22.py:546–561,819–834`는 저장과 환경값 복귀를 확인한다. `docs/manual/administrator.md:941,982–995`에 따르면 다음 백업이나 이후 사본 정리 범위가 달라진다. 실제 백업이나 사본 삭제를 실행하지 않았다.
5. **W03·W06** `test_upgrade_comparison.py:163–184`의 고정·해제 순서에 새 검사 고정을 끼웠다. 해제 요청의 `runId=null`은 첫 검사와 둘째 검사를 구별하지 못한다. 계정은 같은 사용자 ID의 표시 이름을 두 번 바꾼 뒤 첫 이름 저장을 다시 보냈다. `docs/manual/administrator.md:50,920`의 표시 이름 저장과 기준 자료 고정·해제에서 이름 재사용이나 계정 삭제 없이 재현된다.
6. **W08** 검사에서 한 장을 불합격으로 확정하고 보관했다. 남은 재검 0장에서 삭제창을 연 채 다른 탭에서 방금 판정을 되돌려 1장으로 만들었다. 화면은 `RunLifecycle.tsx:96,136–140,169–173`에서 대화상자를 열 때의 수를 유지한다. `messages.sfRun.ts:12–18`은 1장 이상일 때만 확인 불가 경고를 넣는다. `docs/manual/administrator.md:770`은 삭제 전 확인을 요구한다. 일반 재검이 있는 검사도 삭제할 수 있다는 사실 자체는 결함으로 세지 않았다.

**제외한 경우.** `docs/manual/evaluation-sheet.md:13–17`은 저장할 때 판정 기록을 다시 세고 새 평가표로 보관하므로 미리 본 뒤 검사 장수가 바뀌어도 저장한 표를 다시 확인하라고 명시한다. `test_line_answers_2026_12_22.py:161–182`는 전달 실패 통보를 반복했을 때 바뀌지 않아야 하는 경우와 다시 합격한 뒤 또 전달되지 않아 재검으로 돌아가는 경우를 구분한다. `inspection_retention.py:685–695`는 사본 정리 승인이 기한과 장수 안에서 유효하다고 명시한다. 이 경우들은 설계대로 분리했다. 재접수 때 별도 작업이 생긴다는 이유만으로 서로 다른 검사 두 건을 결함으로 세지 않았다. 백업 복원 중 로그인 유지, 실제 시운전·통보 장비와 새 작업이 들어오는 시점의 서비스 중단은 실행하지 않았다.

**나머지 요청에서 구별한 경우** (by reading only)

- 사람이 고른 위치와 서버가 실제로 찾는 번호를 나눠 보았다. 사진 순서를 바꿔도 53·54는 사진 번호와 판, 56은 영역 순번과 해시를 확인한다. 45·46은 이름을 재사용해도 기존 키 번호·판이 있어야 한다. 31은 해제할 보류 번호가 달라지면 거절한다. 이 세 경우와 달리 W01은 같은 영역의 답만 바뀌고 W02·W09는 같은 키나 검사의 중지 사유가 달라졌다. 삭제된 검사와 같은 번호가 복원되는 경우는 실제 복원을 하지 않아 확인하지 못했다.
- 30·40은 화면을 연 뒤 운영 모델을 바꾸고 저장하면 계산을 시작할 때의 모델을 쓴다. 계산 도중 운영 모델이 다시 바뀌면 재확인한다. 두 모델을 실제로 교체해 결과가 뒤섞이는지는 시험하지 않았다. 115는 일반 변경 공지를 띄운 사이 다른 공지가 생기면 현재 세 종류를 함께 지우는 코드다. 버전 전환을 걸쳐 이전 세션에서 이 요청이 도착할 수 있는지는 확인하지 않았다.
- 163은 복원 점검 A가 끝나고 B를 시작한 뒤 A의 취소를 보내도 점검 번호가 없다. 166은 중단 동의 뒤 작업 하나를 더 시작하면 그 번호를 구별하지 않는다. 21·111은 실패 항목을 열고 주소를 바꾼 뒤 재시도하면 번호로 찾은 기존 실패를 현재 설정에서 대기로 돌린다. 실제 점검·서비스 정지·외부 발송은 실행하지 않았으므로 별도 결함으로 세지 않았다.
- 6–8·20·22–24·36·81·141·169는 화면이 보낸 이전 설정이나 판이 달라지면 쓰기를 막는 경로가 있다. 값이 바뀌었다가 정확히 원래 값으로 돌아온 경우와 이전 값을 생략한 구버전 호출은 전부 재현하지 않았다. 로그인 연장과 본인 암호 변경에서 두 요청이 동시에 인증을 마친 경우도 실행하지 않았다.

## C. 한쪽만 기록된 경우 열 가지

먼저 판정과 출하에 쓰이는 사본, 다음으로 학습·평가 자료와 업데이트 승인을 골랐다. W07·W12·W13은 임시 데이터에 기록하는 특정 지점에서 한 번만 공간 부족 오류를 냈다. W07은 사진 반입을 마치고 후보가 든 프로젝트를 쓸 때, W12는 사본 조치가 든 프로젝트를 쓸 때, W13은 계정 감사 함수를 호출할 때 오류를 냈다. 실제 파일시스템의 강제 종료 내구성까지 보장하는 시험은 아니다. 아래의 **읽기**는 **by reading only**다. 실제 디스크를 채우거나 전원을 끊거나 백업을 복원하지 않았고, 다른 저장 지점의 실패는 코드의 순서와 복구 경로까지만 추적했다.

|요청|실패 지점과 남는 것|어디에서 보이고 다시 시도하면 어떻게 되는가|
|---|---|---|
|54 사진 판정 · 읽기|검사 DB에 원장을 연결한 뒤 함께 쓰기를 시작한다. 원장 쓰기 중 예외라면 검사 쪽도 되돌린다. 완료 뒤 사본 이동은 별도다|저장 거절이면 같은 판으로 재시도할 수 있다. 저장 뒤 이동 실패는 조치 대기에 남고 후속 작업이 재시도한다. 이미 저장한 판정 재전송은 이전 판으로 거절한다. `inspection.py:196–245,3813–3839`, `decision_records.py:83,387`|
|52 판정별 복사 · 읽기|임시 폴더를 만든 후 계획을 원장에 먼저 남긴다. 폴더 공개 후 검사 기록과 원장을 차례로 확정한다|공개 여부를 모르면 계획이 남아 실제 파일과 대조한다. 중간 실패 때 공개 취소·정리 경로가 있다. 사용자가 다시 복사하면 별도 폴더가 될 수 있다. `inspection.py:4455–4506`, `live_copies.py:4095,5247`, `docs/manual/limits.md:41`|
|113 합격 사본 조치 · W12|없어진 사본 한 장의 조치 메모를 저장했다. 안쪽 원장이 먼저 확정된 후 바깥 프로젝트 감사 쓰기에서 공간 부족|원장에는 메모가 남아 미조치 목록에서 빠진다. `operations_status.py:787`의 주석대로 처리자와 메모는 원장에 남는다. 다시 보내면 이미 처리한 사본으로 거절되어 프로젝트 감사가 계속 0건이다. 두 곳 기록은 `test_crosscheck_paths.py:588–598`의 정상 조건이다. `operations_status.py:780–791`, `live_copies.py:5537–5565`|
|99 업로드 검사 · 읽기|임시 수신 폴더 → 숨긴 작업 폴더 → 작업 대장 등록 → 검사 폴더 공개 순서다. 마지막 이름 변경 실패 시 등록된 작업과 숨긴 폴더가 남는다|목록 또는 누락된 접수증 조회 때 대장에 있으면 공개하고 없으면 숨긴 작업 폴더를 치운다. 접수 자체를 재시도하면 새 ID다. 수신 도중 강제 종료된 임시 파일은 이 복구의 대상이 아니다. `inspection.py:129–143,173–187,1772–1811`|
|49 검사 삭제 · 읽기|요약·삭제 시각을 프로젝트에 먼저 기록하고 검사 폴더를 지운다|삭제 도중 실패는 503과 정리 대기로 보인다. 해당 시각의 cleanupOf로 다시 정리한다. 복원으로 삭제 기록이 달라지면 409다. `lifecycle.py:387–397,493–496,631–648`, `test_api_v2_lifecycle.py:159`|
|39 현장 후보 · W07|불합격으로 확정한 라인 사진을 반입한 뒤 후보 저장에서 공간 부족. 사진만 먼저 반입되고 후보 기록과 부품 묶음이 빠진다|같은 요청은 성공하지만 기존 사진 분기로 들어가 묶음 키를 복구하지 않는다. 같은 부품 번호의 다른 사진까지 보낸 뒤 실제 분할 준비 함수에서 첫 사진의 묶음 키가 비어 있어 두 그룹이 된다. `test_line_originals.py:618–635`의 정상 후보와 달리 `field_learning.py:838–839`의 동일 부품 묶음 조건이 깨진다. 실제 학습·성능 변화는 측정하지 않았다|
|41 평가 사진 고정 · 읽기|고정 목록을 프로젝트에 쓰기 전에 원본들을 해시 이름으로 옮기거나 쓴다. 도중 실패 시 앞서 쓴 파일이 남을 수 있다|목록이 없으면 고정됐다고 표시하지 않는다. 같은 선택을 다시 고정하면 파일을 다시 쓴다. 다른 선택이면 앞선 파일 정리를 이 경로에서 확인하지 못했다. `field_learning.py:991–1007,1046–1059`|
|37 평가표 · 읽기|JSON을 먼저 쓰고 등록과 감사는 프로젝트 안에서 함께 처리한다. 등록 예외면 파일 삭제를 시도한다|삭제 실패나 강제 종료면 목록 밖 파일이 남을 수 있다. 재요청은 새 번호다. 이미 등록했고 답만 끊기면 표 두 개가 될 수 있다. `evaluation_sheets.py:1029–1054`|
|179 사전 학습 파일 완료 · 읽기|전체 해시 확인 뒤 설치 파일을 교체하고 업로드 폴더를 지운 다음 승인 기록을 쓴다|최초 설치에서 승인 기록만 실패하면 파일은 있으나 미승인이다. 같은 업로드 번호는 다시 쓸 수 없다. 설치 파일 승인 경로에서 다시 확인할 수 있다. `pretrained_registry.py:86–94,137,170–190,345–376`|
|182 업데이트 승인 · W13|차단된 보고서에 승인 파일을 쓴 다음 계정 감사에서 공간 부족|실패한 요청의 승인도 같은 버전·같은 변경의 다음 대조에서 유효하다. 승인자와 사유는 승인 파일에 남는다. 같은 승인 재시도는 409이고 계정 감사는 0건이다. `upgrade_comparison.py:613–628,751–774`, `test_upgrade_comparison.py:374–393`의 정상 승인·감사와 대조했다. 실제 업데이트 전환은 하지 않았다|


## D. 저장·거절 뒤 사람에게 돌아오는 값

브라우저 실행은 범위 밖이라 아래는 모두 **by reading only**다. 경로는 `web/src/` 기준이다. 다시 읽도록 표시한 쿼리는 열린 화면이면 다시 요청하고, 닫혀 있으면 다음에 열 때 읽는다. 재조회가 끝나기 전에도 마지막 조회값이 남을 수 있다. 오류 뒤 초안이 남는 것과 서버가 그 값을 저장한 것은 구별했다.

|화면·요청|성공|거절·응답 유실|근거|
|---|---|---|---|
|시작·취소 98–100, 51|접수 ID로 검사 조회 또는 반환 상태를 넣고 목록 갱신|시작 오류를 보존한다. 접수 후 GET 실패도 시작 실패 경로다. 취소는 정기 조회가 뒤따른다|api/http/index.ts:1851, api/hooks.ts:1042–1079, api/lineHooks.ts:39, screens/inspection/StartView.tsx:68|
|사진 53–55|서버의 행으로 교체하고 요약·목록·근거를 갱신한다. 방금 확정은 실제 저장된 답을 확인한다|행·요약 재조회, 사진 번호와 오류 표시|api/hooks.ts:1253–1293,1305, screens/inspection/useDecisions.ts:277–320,350–395|
|영역 56|응답 본문 대신 보낸 영역·답으로 알림, 행과 요약 다시 조회|오류 메시지 후 같은 재조회|api/lineHooks.ts:21, screens/inspection/CarryPanel.tsx:114–139|
|보관·삭제 49–50|반환된 삭제 시각과 정리 상태 이용|응답이 없어도 보관 여부·디스크와 검사 목록 다시 조회|api/lifecycleHooks.ts:82–106, screens/inspection/RunLifecycle.tsx:90–174|
|복사·보고서 52,58,38|복사 결과와 검사 상태 갱신. 보고서는 작업 ID로 추적하고 받기 전에 원본 변화 확인|복사 중 결과 변경·재검토 오류는 행도 갱신, 보고서 시작 실패는 작업 번호 없음|api/hooks.ts:1330, api/lifecycleHooks.ts:204–254, screens/inspection/RunView.tsx:1297, screens/result/ReportButton.tsx:74–112|
|실시간·라인 재개 59,47|검사 화면은 응답 상태 반영. 운영 현황은 성공·실패 모두 입력 상태 재조회|검사 화면은 오류와 기존 상태, 이어서 정기 조회. 운영 현황은 재개 응답과 조회한 상태를 구분|api/lineHooks.ts:52, screens/inspection/WatchPanel.tsx:22–62, screens/operation/OperationOverview.tsx:623–659|
|키 44–46|발급 원문은 응답에서 받는다. 회수는 성공 즉시 회수 표시 후 다시 읽는다|키 목록·운영 현황 갱신, 충돌한 편집은 다시 읽기 안내|api/lineHooks.ts:74–123, screens/admin/LineKeysPanel.tsx:167,230–252,638|
|라인 판정 79|서버 이력으로 예외 결과 구분, 일반 문장은 보낸 판정, 되돌리기는 받은 판 번호|목록·현황·근거를 다시 읽지만 오류를 닫기 전에는 보낸 행을 계속 보여 주며 판정 단추를 막는다. 77·78은 장비 전용이라 화면 없음|api/projectAccess.ts:390, screens/inspection/LineReview.tsx:85–127,155–188|
|보관·GPU 81,141,169|돌아온 설정을 반영|입력 초안 유지, 이전 값과 달라지면 저장 중지·다시 읽기|api/lineOriginalsHooks.ts:18, api/lifecycleHooks.ts:188, api/gpuHooks.ts:46, screens/admin/LineOriginalsCard.tsx:281–310, StoragePanel.tsx:329–353, GpuPanel.tsx:228–265|
|변화 감지 29–32|허용 범위는 반환값으로 영수증, 해제·기준은 응답으로 현황 교체, 보류 설정은 재조회|허용 범위 충돌은 재조회. 보류 사유는 거절 시 남고 새 보류 ID면 편집창 교체. 현황은 30초 주기|screens/field/DriftScreen.tsx:499–516, screens/operation/DriftWatch.tsx:38,204,240,265–274,378–422|
|후보·고정·비교 39–41|후보·고정은 목록 재조회, 비교는 작업 결과 사용|판 충돌은 선택 취소·해당 항목 제거 후 조회, 다른 오류는 해당 행에 이유 표시 가능|api/field.ts:27–44, screens/field/FieldScreen.tsx:298–365,698–717|
|평가표 36–37,140,160|만든 표의 ID로 이동, 설정은 목록과 미리 보기 재조회|거절 때도 다시 조회, 실패 문장 표시|api/evaluationSheets.ts:107–145, screens/operation/EvaluationSheets.tsx:206–211,268,307,393,453|
|메일·통보 20–24,111|메일 설정은 응답, 통보는 재조회. 시험은 접수 뒤 전송 상태 별도 조회|저장 실패는 재조회. 재시도 뒤 두 경로 모두 실패 목록 갱신|api/alertMailHooks.ts:19–76, api/lineHooks.ts:156–198, screens/operation/FailedMailAlerts.tsx:8, OperationalNotices.tsx:63|
|운영 112–115|조치 건수는 요청 배열 길이로 안내하고 현황 재조회. 기준 저장은 초안 제거 후 조회|확인 실패도 현황 갱신, 사본 메모 유지. 기준은 일반 거절 시 재확인|screens/operation/PassCopyNotice.tsx:157–174, LedgerLossNotice.tsx:29, UpgradeNotices.tsx:26, CriterionEditor.tsx:160–185|
|백업·사본·업데이트 161,163–168,182–183|반환된 서버 현황으로 교체. 기한 저장 성공 때 초안 제거|거절 시 다시 조회. 기한 입력은 남고 포함 확인은 해제|api/setupHooks.ts:146–274, screens/admin/BackupActions.tsx:157–211, CopyRetentionCard.tsx:17–49, UpgradeComparisonCard.tsx:332–400, CopyReportCard.tsx:30|
|등록 폴더 170–176|성공 때 등록·검사 목록 갱신, 확인 문구는 선택한 이름으로 표시|거절 이유와 수동 재조회 제공. 목록을 다시 읽으면 충돌한 편집을 정리|api/gpuHooks.ts:77–124, screens/admin/FoldersPanel.tsx:301–325,720–757|
|사전 학습 177–181|수신 위치 응답 검사, 끝나면 상태 재조회|거절 뒤에도 조회, 이어 받기는 서버 위치 사용|api/http/setupHttp.ts:48–59, api/setupHooks.ts:289–338|
|계정 8개|로그인·연장·본인 변경은 세션 응답, 계정 목록 변경은 결과 확인 후 재조회|계정 오류는 행에 표시하거나 재조회 안내, 재설정 인계는 확인 성공 뒤만|api/session.ts, screens/TeamSession.tsx:322,435,489,651–691,758–817,937|
|도우미 6–8,13|설정은 다시 읽어 판과 응답 대조, 첨부는 반환된 식별자 사용|412 또는 확인 실패는 충돌 표시 후 다시 읽기, 첨부 오류 전달|assistant/AssistantSettings.tsx:168–195,207–255, assistant/http.ts:146–211|

**W14를 화면에서 따라가는 순서** (by reading only)

1. `운영 → 현황 → 라인 재검 확인 시작`에서 사진이 없고 직접 확인 양식이 뜨는 재검을 연다. 부품을 확인한 뒤 `부품을 직접 확인했습니다`를 선택하고 `확인한 내용`에 “외관 확인 중 균열 발견”을 적는다. 안내는 “확인한 방법과 결과를 적으십시오. 판정 기록과 CSV에 남습니다.”다. `messages.review.ts:53–59`, `screens/inspection/LineReview.tsx:155–181,446–490`에서 확인했다.
2. 양식이 0.4초 이상 보인 뒤 `불합격으로 확정`을 누른다. `LineReview.tsx:85–91,230–250`에서 판 번호, NG, 열람 정보와 팀의 맡기 확인값을 보내지만 `partChecked`와 `note`를 뺀다. `api/projectAccess.ts:390–391`은 이 본문을 그대로 PUT 한다.
3. 서버는 받은 확인 내용이 없으므로 `notStored`가 빈 목록이다. 일반 불합격 성공이면 입력란을 숨기고 “불합격으로 확정했습니다.”를 보인다. `LineReview.tsx:96–114,446–450,497–554`, `messages.review.ts:23`에서 누락을 알리는 문장이 없다.
4. `docs/manual/inspector.md:18,22`와 `backend/tests/test_unproven_side_values_2026_12_22.py:59–68`대로 불합격은 메모와 무관하게 받는다. 메모를 실제로 보내면 서버는 빠진 항목을 알린다(`backend/api/v2/line_inference.py:1711–1717,1772`). 문제는 불합격일 때에도 입력란 밑에서 저장된다고 안내하는 점이다. 불합격 판정 자체의 유실로 세지 않았다.

화면을 열어 배치나 실제 네트워크 응답 순서를 확인하지 않았다. 판정 요청 자체의 두 번째 확인과 역할별 차이, 도우미 승인 경로, 다른 작업자가 맡은 이름 재사용 문제는 제외했다.


## 실행 기록

개발 서버 `mvr`에서 새 시험 파일 하나만 매번 한 프로세스로 실행했다. 제품 코드와 기존 시험은 바꾸지 않았다. 기존 도우미 함수와 임시 데이터, 대체 검출기와 라인 입력, 모의 백업 예약을 사용했다. 시험한 답은 팀 서버의 로그인한 관리자 한 명이 보낸 요청이다. 외부로 메일·통보를 보내지 않았다.

|실행 순서|대상|통과|건너뜀|실패|예상 실패|
|---|---|---:|---:|---:|---:|
|mvr 초안 `--runxfail`|W01–W07|0|0|7|0|
|mvr 확장 `--runxfail -p no:mv_free_apps`|W01–W13|0|0|13|0|
|mvr 최종 `-q --tb=short`|W01–W13|0|0|0|13|
|mvr 최종 `-q --tb=short --runxfail`|W01–W13|0|0|13|0|

처음에는 `python` 명령이 없어 시험 시작 전에 종료했다. 이후에는 개발 서버의 프로젝트용 파이썬으로 `-m pytest`를 실행했다. 초안의 W07은 최초 사진의 묶음 키까지, 확장판부터는 같은 부품의 두 사진이 실제로 몇 묶음이 되는지 확인했다. W05는 화면처럼 기존 사본 제외를 명시했고 최종 W12는 첫 실패 직후 미조치 수도 다시 조회했다. 최종 두 실행은 같은 시험 파일이다. 각 시험은 `strict=True, raises=LostChange`로 마지막 조건에만 예상 실패를 허용한다. 최종 `--runxfail`의 13건 모두 준비 단계가 끝나고 시험 파일 22행에서 `LostChange`로 실패했다. 아래는 실패한 시험의 전체 이름이다.

```text
W01 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_unseen_defect_cannot_be_withdrawn
W02 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_resume_only_the_error_shown
W03 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_unpin_only_the_inspection_shown
W04 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_backup_count_retry_preserves_new_count
W05 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_copy_retention_retry_preserves_stop
W06 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_rename_retry_preserves_correction
W07 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_retry_keeps_part_group_after_import
W08 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_delete_with_a_new_open_review
W09 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_resume_only_the_pause_shown
W10 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_registration_preserves_unrelated_text
W11 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_confirm_only_the_directory_checked
W12 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_acknowledgement_survives_project_write_failure
W13 backend/tests/test_crosscheck_writes_operation_2026_12_29.py::test_approval_does_not_escape_a_failed_audit
```

새 파일과 시험 이름을 참조하는 기존 시험은 없었다. 전체 백엔드 시험과 기존 시험 파일의 별도 실행, 웹 시험, 브라우저, GPU, 외부 실행 환경은 사용하지 않았다. 개발 서버에서 시작한 pytest 네 번이 모두 종료됐다. 해당 시험의 남은 프로세스는 0개로 따로 중지할 대상이 없었다. `mvr --drop`으로 작업 사본과 임시 자료를 정리했다.
