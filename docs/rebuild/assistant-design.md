# 네 화면을 함께 조작하는 서버 도우미

작업자는 시작 화면에서 “이 폴더로 불량 검사 모델을 만들어 줘”라고 말한다. 도우미는 폴더 선택 창을 띄우고, 사용자가 고른 사진을 공장 서버에 등록한다. 사용자는 다음 단계가 무엇이고 어떤 자료가 부족한지 화면에서 본다. 이 설계에서 학습·판정은 공장 서버가 실행한다. 대화 모델은 허용된 제품 작업을 선택하고 그 결과를 설명한다.

## 이전 제품에서 실제로 된 일

이 절의 파일은 모두 `archive/pre-rebuild-20261201` 기준이다. Electron main의 `src/main/assistant/ipc.ts`, `service.ts`, `siwcConnection.ts`, `siwcProtocol.ts`, `siwcStore.ts`, `keyStore.ts`가 계정과 키를 renderer에서 분리했다. ChatGPT는 시스템 브라우저·임시 loopback 콜백으로 PKCE, state, nonce, 서명·issuer·audience와 계정 일치를 검사했다. 계정별 등록 ID·선택 모델·갱신 토큰을 보호 저장하고 플랜 사용 scope를 확인했다. 로컬 웹 모드도 같은 컴퓨터의 native helper가 필요했다. 앱 사용자 로그인과 ChatGPT 연결은 따로 했다.

`src/main/assistant/providers.ts`에는 API 키 기반 OpenAI Responses 또는 Chat Completions, Anthropic Messages, 호환 로컬 서버, 모델 목록 조회 어댑터가 있었다. 공개 화면은 최종적으로 ChatGPT 전용이었다. 키 어댑터 존재만으로 화면 선택을 지원했다고 볼 수 없다. SIWC는 사용자의 모델을 조회·선택해 스트리밍 Responses로 질문·구조화된 상태·도구 정의를 보내고, 도구 결과를 후속 입력으로 돌려줬다. 모델별 추론 강도와 이미지 허용 여부를 확인했다. 명시 첨부 한 장(PNG/JPEG/WebP 5MB·2400만 화소 이하)을 최대 긴 변 2048px로 방향 보정하고 메타데이터를 제거했다. 다음 질문은 새로 첨부한다. 계정 변경이나 한도 초과 때 다른 유료 경로로 전환하지 않았다.

`src/renderer/components/assistant/AssistantPanel.tsx`, `AssistantTaskCard.tsx`, `AssistantRunLog.tsx`가 대화·작업·복구 기록을 보여 줬다. `src/renderer/services/assistantTasks/catalog.ts`가 계획 인자를 검사하고 `appActions.ts`, `runner.ts`, `controller.ts`가 기존 화면 작업을 실행했다. `backend/api/routes_assistant{,_tasks}.py`와 `backend/engine/assistant_{tasks,run,log,qualification}.py`가 계획, 실행 상황, 평가 근거와 기록을 다뤘다. 다음은 카탈로그의 14가지 행동 전체다.

|단계|허용한 행동|
|---|---|
|준비|create_project, import_dataset, save_split, configure_training, configure_input_recipe|
|라벨·학습|generate_label_drafts(기학습/문구), analyze_label_quality(재검토 큐), start_training|
|평가·사용|evaluate_model, save_flow(단일 모델), evaluate_flow, inspect_test, export_report|
|안내|open_step|

14개 계획 행동 외에 `src/renderer/services/assistantTools.ts`에는 즉시 읽기·안내와 개별 쓰기 도구가 있었다. list_app_commands/describe_app_command로 설치된 HTTP·CLI 기능을 찾고 read_app_command는 승인된 읽기 목록만 호출했다. read_app_features, inspect_app_screen, read_app_diagnostics, read_task_status, read_status와 dataset/draft/training/evaluation/error 전용 읽기로 상태를 얻었다. open_next_action/open_pending_draft/open_step으로 이동하고 prefill_split/prefill_training으로 입력을 준비했다. assign_class, save_split, generate_label_drafts, start_training 같은 수동 쓰기는 미리보기 확인을 거쳤다. propose_task는 위의 제한된 계획 실행기로 연결됐다. 삭제·승인·권한 변경 등은 사용자에게 해당 화면을 안내했다.

준비된 위임 요청은 계획을 저장하고 연속 실행했다. 설명 전용, 이전 수동 계획 확인, 누락 자료 요청, 일시정지를 구분했다. 원클릭도 같은 실행기를 사용했다. 작업 번호 조회·재시작 복구에는 GPT를 호출하지 않았다. 다음 단계 일시정지와 진행 중 학습 취소는 별도였다. 사람 정답·채택·품질 승인에는 실제 검토가 필요했다. 설계 초기안보다 후기 검증 기록을 우선했다. 사용자 참여로 **로그인, 플랜 동의, 모델 선택, 재시작 후 유지, 텍스트 응답 한 번**을 확인했다. 실제 계정의 도구 왕복·이미지·토큰 갱신/철회·한도·다른 OS와 현장 완주는 미확인이다. 이 조사에서는 계정을 사용하지 않았다. 근거는 구판 `docs/product-direction-easy-labeling-agent.md` §14~18 및 246·299행, `docs/assistant-tasks.md`, `docs/qa/2026-10-24-chatgpt-connection.md`, `docs/verification/2026-10-29-continuous-assistant-training.md`다.

## 실행 계약과 도구 목록

현재 `0606a531`의 서버에서 `backend.main.create_app().openapi()`를 읽었다. 전체 HTTP 작업 375개, v2 21개다. 아래 도구 이름은 현재 operationId의 함수명 부분에서 얻은 **제안 이름**이다. 현재 브랜치에 도우미는 없다. API 주소는 모두 `/api/v2` 기준이다.

|도구|HTTP 작업|
|---|---|
|`list_projects`|`GET /projects`|
|`create_project`|`POST /projects`|
|`get_project`|`GET /projects/{project_id}`|
|`patch_project`|`PATCH /projects/{project_id}`|
|`delete_project`|`DELETE /projects/{project_id}`|
|`import_photos`|`POST /projects/{project_id}/imports`|
|`list_photos`|`GET /projects/{project_id}/photos`|
|`photo_thumbnail`|`GET /projects/{project_id}/photos/{photo_id}/thumbnail`|
|`patch_photo`|`PATCH /projects/{project_id}/photos/{photo_id}`|
|`delete_photo`|`DELETE /projects/{project_id}/photos/{photo_id}`|
|`delete_photos`|`POST /projects/{project_id}/photos/delete`|
|`create_label`|`POST /projects/{project_id}/labels`|
|`rename_label`|`PATCH /projects/{project_id}/labels/{label}`|
|`delete_label`|`DELETE /projects/{project_id}/labels/{label}`|
|`start_training`|`POST /projects/{project_id}/training`|
|`get_job`|`GET /projects/{project_id}/jobs/{job_id}`|
|`cancel_job`|`POST /projects/{project_id}/jobs/{job_id}/cancel`|
|`model_results`|`GET /projects/{project_id}/models/{model_id}/results`|
|`predict`|`POST /projects/{project_id}/models/{model_id}/predict`|
|`put_annotation`|`PUT /projects/{project_id}/photos/{photo_id}/annotation`|
|`detection_original`|`GET /projects/{project_id}/photos/{photo_id}/original`|

서버 시작·CI에서 라우트의 고정 operationId, 경로 변수, JSON Schema, 파일 인자, 응답, 권한, 비용 등급, 확인 정책을 합쳐 도구를 만든다. 자연어 이유·예시만 별도 관리한다. 업로드는 승인된 파일 핸들, 바이너리 응답은 공장 서버의 이미지 핸들로 치환한다. 도구가 만든 HTTP 요청도 같은 사용자 세션·인증 미들웨어·프로젝트 범위·도메인 검증을 통과해야 한다. 임의 URL·파일 경로·셸·관리 토큰을 도구 인자로 받지 않는다.

CI에서는 (1) 공개 v2 operationId 집합과 도구 바인딩 집합을 양방향 비교, (2) 웹 Api 메서드와 화면 동작을 한 개 이상 operationId 또는 명명한 화면 명령에 대응, (3) 같은 fixture에서 수동/도우미의 최종 상태와 실패 응답 비교, (4) 권한 없는 사용자와 프로젝트 교체 중 쓰기 거부를 확인한다. 도우미 자체 세션 관리·공급자 비밀 입력 같은 제어면은 재귀 호출 도구에서 제외하고 사용자 직접 입력 요청으로 분류한다. 새 라우트나 UI 버튼에 대응 항목이 빠지면 병합 검사를 실패시킨다.

### 사람이 보는 흐름과 서버 상태

1. **시작.** 대화의 현재 프로젝트와 사용자, 서버가 허용한 작업 종류를 읽는다. 목적이 사진 단위 양불이면 분류로 제안하고, 위치가 필요하면 검출 또는 분할을 설명한다. 폴더 선택은 사용자가 브라우저에서 직접 한다. 세션·프로젝트·만료 시각에 묶인 업로드 핸들을 받아 가져오기 원장을 열고 완료·누락 수를 표시한다.
2. **사진과 이름표.** 페이지 단위 사진 ID, 클래스별 수, 미지정 라벨, 원본/라벨 revision, 분할·중복·검수 상태를 조회한다. 폴더명으로 정상 역할이 불명확하면 예시와 질문을 제시한다. 검출·분할은 상자·마스크 초안을 표시하고 수정·채택으로 확정한다. 클래스별 독립 시험 수와 제외 대상을 보여 준다.
3. **만들기.** 사용할 자료 버전, 모델, 예상 자원과 상한, 할 작업을 카드로 제시한다. 위임 범위 안이면 학습을 접수하고 idempotency key와 실제 job_id를 먼저 저장한다. 서버 이벤트/제한된 폴링으로 epoch·대기·중단 중·완료를 갱신한다. 사용자나 브라우저가 떠나도 원장이 이어진다. 계획 멈춤과 학습 중단 버튼을 따로 둔다. 워커 종료·예약 해제 확인 뒤 중단 완료를 표시한다.
4. **확인하고 쓰기.** 원장이 가리키는 model_id로 결과를 조회한다. 선정에 쓴 검증셋이면 그 사실과 맞힌 장수, 실제 미검/과검을 표시한다. 새 사진은 승인된 핸들로 서버 내 predict에 보내고, 이름표·근거·확신도·재검 여부를 표시한다. 근거 부족·자료 변경 시 경고를 화면과 대화에 함께 남긴다. 생산 배포와 사람 품질 승인은 별도 작업이다.

왼쪽의 실제 작업 화면에서 데이터와 결과가 즉시 갱신되고 도우미 카드에는 진행 단계·대상 수·각 결과로 가기·다음 행동·멈춤이 보인다. 화면 이동/강조는 서버의 구조화된 화면 명령을 브라우저가 실행한다. 접속 중인 탭이 없으면 요청을 대기시킨다. 화면 선택과 실제 저장은 다른 이벤트다.

### 권한·중단·비용

계획에는 사용자·프로젝트·데이터/라벨/모델 버전·허용 작업·만료 시각을 고정한다. 요청마다 세션과 객체 권한을 재검사하고 배경 작업의 다음 쓰기 전에도 다시 검사한다. 개발 프록시의 단일 토큰은 다중 사용자 운영에 부적합하다. 조회/설명은 즉시, 위임한 가역적 쓰기는 카드에 기록하면서 진행한다. 사진·프로젝트 삭제는 서버가 영향 수·종속 모델·복구 가능 기간을 미리 계산한다. 실제 사용자 클릭으로 발급한 일회용 승인을 정확한 대상 집합·revision·작업 ID에 묶고 원자적으로 소비한다. 대상이 바뀌면 재확인한다. 이미지의 글자와 모델 답변은 승인 근거로 쓰지 않는다.

관리자는 프로젝트별 토큰·금액·GPU시간·동시 작업 수·HPO 횟수 상한을 둔다. 실행 전 예약, 후 실제 사용량 정산, 한도 초과·고비용·외부 이미지 전송은 개별 확인한다. 가격·소요시간을 모르면 추정 불가로 표시하고 작은 상한부터 적용한다. 실패한 네트워크 호출도 비용이 발생할 수 있다. 계정/모델 자동 변경은 금지한다. 감사에는 actor, 실행·부모 호출 ID, operationId, 대상/버전, 승인 근거, 결과·전후 차이, job_id/model_id, 사용량과 외부 전송 종류를 저장한다. 키·원본 이미지·사용자 경로는 로그에서 제외하고 보존 기간·열람 권한을 정한다.

409는 현재 상태를 다시 읽어 계획을 갱신한다. 401/403은 보류 후 재인증 또는 권한 요청, 422는 잘못된 인자를 사용자에게 보여 준다. 429는 예산/사용 한도를 표시하고 멈춘다. 타임아웃 뒤 GET/작업 원장으로 기존 요청을 먼저 찾는다. 응답 유실 때 학습·삭제를 새로 접수하지 않는다. 재시작 시 복구 잠금과 이벤트 순번으로 실행자를 하나로 제한하고 결과 불명은 수동 확인 상태로 남긴다.

## 공급자와 공장 밖으로 나가는 자료

|선택|소유자가 준비할 것|전송 범위와 운용 차이|
|---|---|---|
|회사 OpenAI API 프로젝트|관리자가 결제·키·모델 허용 목록·예산·보존 조건을 설정. 서버 비밀 저장소에서 읽고 폐기·교체.|질문, 필요한 대화 요약, 도구 스키마, 익명 사진/클래스 ID, 건수·오류·결과와 도구 응답을 OpenAI에 전송한다. 한국어 클래스명·파일명도 민감할 수 있어 로컬 별칭으로 매핑한다. 별도 승인된 이미지 모드에서만 아래의 축소 사진이 추가된다.|
|사용자 ChatGPT 플랜|기존 Electron 로그인 흐름을 공유 LAN 서버에 그대로 배치할 수 **없다**. 브라우저의 127.0.0.1 콜백은 작업자 PC로 향하고 서버의 리스너에는 닿지 않는다. 웹사이트 신원 로그인만으로 추론 권한을 얻지도 않는다.|공식 자체 VM 절차는 같은 사용자·워크스페이스가 로컬에서 OAuth를 마치고 보호된 등록 자격을 안전하게 VM으로 옮겨 단독 갱신하는 방식이다. 호스트별 사용 귀속·철회에도 제한이 있다. 이는 다중 사용자 웹 배포의 승인 근거가 아니다. 원격 호스팅/유료 제품은 OpenAI에 별도 문의하여 지원 등록·리디렉션·계정 분리 조건을 확인할 때까지 옵션을 닫는다. 지원 시 같은 텍스트/선택 이미지와 해당 사용자 OAuth 인증이 OpenAI에 전달된다.|
|타사 클라우드|관리자가 해당 회사 계약·리전·키·도구/vision 모델을 선택. 예를 들어 Anthropic Messages 어댑터는 도구 입력과 결과 블록을 번역한다.|같은 최소 텍스트와 선택 이미지를 **선택된 회사**에 전송한다. 도구 스키마·병렬 호출·비용·보존 정책을 각각 검증한다. 인터넷 장애 시 다른 공급자에 재전송하지 않는다.|
|완전 폐쇄망|라이선스가 맞는 instruction/tool 모델과 런타임을 내부 반입, VRAM과 학습 GPU 분리 또는 예약, 모델 버전 고정.|사진·질문·도구 결과는 LAN 안에만 둔다. 시각 모델이 없으면 내부 비전 엔진이 만든 수치·상자·마스크만 사용한다. 작은 모델은 긴 다단 계획, 한글 클래스·ID 구별, 인자 선택 신뢰도가 낮을 수 있다. 한 단계씩 스키마 검증하고 실패 시 화면의 결정적 실행기로 이어 준다. 제품 수준 품질은 실측 전 미정이다.|

기본 정책은 **외부 사진 전송 0장**이다. 공장 서버에서 원본·썸네일·마스크를 가시화하고 도구에는 불투명 핸들과 요약만 돌려준다. 원본 경로/URL·base64가 문자열 도구 결과나 오류에 들어가도 송신 직전 차단한다. 예외 모드를 허용한 사이트는 사용자가 특정 한 장의 크롭·축소·메타데이터 제거 결과, 공급자와 모델을 보고 이번 요청만 승인한다. 로컬 추론·이미지 선택과 외부 전송 승인 이벤트를 분리한다. 완전 폐쇄망은 모델 다운로드·텔레메트리·외부 라우팅도 설치 시 차단한다.

공식 문서는 OSS/로컬 플랜 사용 범위, 원격 앱 문의, VM 이관 절차와 Responses 제약을 각각 설명한다. [플랜 사용 범위](https://developers.openai.com/siwc/token-sharing-open-source) · [계정 등록](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [자체 VM 이관](https://developers.openai.com/siwc/token-sharing-open-source/self-hosted-vms) · [미리보기 제한](https://developers.openai.com/siwc/token-sharing-open-source/preview-limitations)

## 현재 웹 동작 중 v2로 바로 수행할 수 없는 것

`web/src/api/types.ts`, `api/http/index.ts`, `screens/`, `components/files.ts`, `theme.tsx`, `messages.ts`에서 HTTP·모의·화면 전용 동작을 대조했다. 앞으로 지원할 분할은 아직 새 웹 편집/학습/판정 전체가 비어 있다. 현재 실제 작업 종류 선택지는 양불·종류 분류와 축 정렬 검출이다.

|위치|v2 공백과 대응|
|---|---|
|시작|샘플 정보·프로젝트 복제, 준비된 시험 예시 목록/샘플 ID로 판정. 서버 seed manifest·샘플 가져오기, 저장 사진 ID 판정을 추가한다. 프로젝트 이름·정상 라벨 수정/삭제는 현 API를 그대로 사용한다.|
|사진|파일/폴더 선택·드롭·브라우저 파일 권한은 사람에게 요청한다. 다중 선택·끌어 이동·중복 찾기·클래스별 그룹·분할 개수는 읽기와 기존 쓰기의 합성이다. 대량 이동은 여러 PATCH 중 일부 실패할 수 있어 원자적 배치 작업을 추가한다. 상자 그리기/선택·크기 조정·삭제·결함 없음의 편집 중 상태는 브라우저 명령, 저장은 revision을 포함한 annotation PUT.|
|만들기|시간 추정, ‘보통’ 속도, 이미지 크기와 장치 직접 선택에 서버 계약 없음. 준비 확인·단계별 설명은 응답을 조합한다. 레시피별 옵션·장치 가능 범위·근거 있는 추정치를 제공한다.|
|확인|오답 ‘비슷한 사진’·‘그대로’와 검토 처리 이력은 미지원. ‘이름 변경’은 실제 라벨 PATCH지만 처리 표시가 메모리에만 남는다. 결과 탐색·전후 사진·범례 필터는 화면 명령. 모델 비교·내보내기·일괄 검사는 고급 서랍의 예고 항목이다.|
|폴더 검사|레시피 기본값, 입력/출력 폴더 핸들, 지금/계속 감시, 임계값 미리보기·재검 범위, 결과별 폴더 분리·CSV, 시작/진행/정지. 기존 project PATCH.reviewThreshold는 설정 한 값만 담당한다. 허가된 서버 공유 폴더와 업로드 배치의 수명을 명시하고 inspections 작업을 연결한다.|
|공통|화면 전환·방문한 단계(markStep)·선택/접힘·고급 서랍·테마·대화상자·확인/취소·토스트·재시도·입력 초점은 서버 데이터 변경과 구별한다. open_screen/select/show_dialog 등 target ID 기반 이벤트 및 탭 ACK로 제어한다. 폴더 선택·인증·동의는 사용자 직접 행위로 요청하고 결과를 기다린다.|

## 구현 단계와 완료 조건

1. **인증·권한과 자원 계약, 2~3인주.** 사용자 세션/CSRF, 프로젝트 권한, 파일 핸들과 저장소 범위, 읽기와 쓰기 감사. 같은 프로젝트의 다른 사용자와 다른 프로젝트의 동일 파일명을 사용하는 대화·수동 경로의 접근 결과가 같아야 한다.
2. **도구 생성과 서버 실행 원장, 2~3인주.** 위 21개 등록, 승인·비용·재시도·취소와 상태 스트림을 구현한다. 모의 공급자로 중복 접수, 권한 철회, revision 충돌, 브라우저 새로고침과 서버 재시작을 시험한다.
3. **네 화면과 회사 키 연결, 2~3인주.** 프로젝트 생성→폴더 가져오기→준비 부족 질문→학습→평가→새 사진 판정의 수동/대화 결과를 비교한다. 실계정으로 텍스트와 도구 왕복, 초과 예산 거부를 별도 확인한다. 이미지 전송 0 모드의 실제 outbound payload도 검사한다.
4. **빠진 제품 동작, 3~6인주부터.** 샘플·검토 기록·분할·임계값·배치 검사부터 아래 구 API를 공통 v2로 옮긴다. 모델/패키지별 상세 기간은 [기능 인벤토리](capability-inventory.md)에 있다. 새 기능마다 UI와 도구의 동일 입력·최종 상태를 회귀로 묶는다.
5. **폐쇄망/타사, 공급자별 1~3인주.** 한국어 요청·잘못된 ID·누락 라벨·파괴적 요청·도구 실패·장기 작업을 같은 고정 사례로 평가한다. 모델별 허용 작업을 줄여야 할 때에는 결정적 명령 선택기로 모든 기능에 도달하도록 한다. 개인 플랜의 다중 사용자 서비스 승인은 일정 외 의존성이다.

## 남아 있는 백엔드 작업 전수 대조표

다음은 같은 OpenAPI에서 v2 외부에 등록된 354개 작업이다. 첫 열에 둘째 열의 상대 경로를 붙인다(단독 /는 자원 자체). 같은 사용자 효과가 v2에도 있는 부분은 프로젝트 기본 CRUD, 라벨/사진 기본 수정, 가져오기, 기본 학습 접수·진행·취소, 단일 모델 결과·판정이다. 그 외 옵션·이력·내보내기·워크스페이스·팀·원장·작업은 새 계약이 필요하다. 예전 경로가 등록되어도 삭제한 모델의 실제 실행을 보장하지 않는다. 계정 비밀·관리·복구는 해당 역할과 명시적 UI가 있을 때만 도구로 공개한다. 상태 감시 WebSocket(`backend/api/websocket_telemetry.py`), 서버 전용 CLI·워커 진입점은 HTTP 집계 밖이다. 예약·마이그레이션·저장소 복구 등 내부 함수를 일반 사용자 작업으로 노출하지 않는다.

|기존 자원|구현된 HTTP 작업|
|---|---|
|`/health`|`GET /`|
|`/api/context`|`GET /` · `POST /artifacts` · `GET /artifacts/{artifact_id}` · `GET /artifacts/{artifact_id}/content`|
|`/api/errors`|`GET /` · `GET /{code}`|
|`/api/artifacts`|`POST /uploads` · `GET /uploads/{upload_id}` · `PUT /uploads/{upload_id}` · `DELETE /uploads/{upload_id}` · `POST /uploads/{upload_id}/complete` · `GET /{artifact_id}/content` · `POST /{artifact_id}/pins` · `DELETE /pins/{pin_id}` · `DELETE /{artifact_id}` · `POST /gc`|
|`/api/project`|`POST /compatibility/preview` · `POST /compatibility/apply` · `POST /compatibility/recover` · `POST /compatibility/global-preview` · `POST /create` · `POST /open` · `GET /current` · `PUT /update` · `GET /list` · `GET /labelsets` · `POST /labelsets` · `PUT /labelsets/{set_id}/activate` · `POST /backup` · `GET /template` · `GET /retention` · `PUT /retention/policy` · `POST /retention/pins` · `POST /retention/trash` · `POST /retention/restore-trash` · `POST /restore` · `GET /preferences` · `PATCH /preferences`|
|`/api/accounts`|`GET /config` · `POST /bootstrap` · `POST /login` · `POST /logout` · `GET /me` · `GET /users` · `POST /users` · `PATCH /users/{user_id}` · `DELETE /users/{user_id}/sessions` · `PUT /projects/{project_id}/members` · `GET /projects/{project_id}/members` · `DELETE /projects/{project_id}/members/{user_id}` · `POST /projects/{project_id}/enroll-administrator` · `GET /projects/{project_id}/audit` · `POST /select-project` · `POST /oidc/start` · `POST /oidc/callback` · `POST /oidc/identities`|
|`/api/dataset`|`POST /masks/import` · `POST /masks/export` · `GET /masks/download/{export_id}` · `POST /generate` · `GET /current-summary` · `POST /import` · `POST /import-industrial` · `POST /split` · `GET /images` · `GET /raw/{image_path}` · `GET /thumbnail/{image_path}` · `POST /artifacts/ingest` · `PUT /metadata/class-override` · `POST /imports` · `POST /imports/archive` · `GET /imports/{job_id}` · `POST /imports/{job_id}/cancel` · `POST /imports/{job_id}/resume` · `POST /imports/{job_id}/accept` · `GET /revisions` · `GET /revisions/{revision_id}/images` · `GET /revisions/{revision_id}/duplicates` · `GET /revisions/{revision_id}/source-status` · `GET /revisions/{revision_id}/gaps` · `POST /operations/backups` · `GET /operations/backups/{job_id}` · `POST /operations/backups/{job_id}/resume` · `POST /operations/backups/{job_id}/cancel` · `GET /operations/backups/{job_id}/download` · `POST /operations/backups/{job_id}/restore` · `GET /operations/restores/{job_id}` · `POST /operations/restores/{job_id}/resume` · `POST /operations/restores/{job_id}/cancel` · `GET /library/images` · `POST /library/resolve` · `GET /versions` · `POST /versions` · `GET /versions/{version_id}` · `GET /versions/{version_id}/verify` · `POST /versions/{version_id}/restore` · `GET /metadata/statistics` · `GET /metadata` · `GET /metadata/image` · `POST /metadata/bulk` · `PATCH /metadata/{image_uuid}` · `GET /metadata/duplicates` · `GET /metadata/split` · `POST /metadata/split` · `POST /formats/import` · `POST /formats/export` · `GET /formats/download/{export_id}`|
|`/api/class-rename`|`POST /preview` · `POST /apply`|
|`/api/compute`|`GET /reservations` · `GET /capabilities` · `GET /devices` · `GET /inputs` · `GET /jobs` · `GET /jobs/{job_id}` · `POST /jobs/{job_id}/cancel` · `GET /jobs/{job_id}/results`|
|`/api/job-events`|`GET /`|
|`/api/annotations`|`POST /save` · `POST /batch_save` · `GET /{image_id}` · `DELETE /{image_id}` · `GET /{image_id}/mask` · `GET /{image_id}/recovery` · `POST /{image_id}/restore/{recovery_id}` · `POST /auto-select` · `POST /shape-converter`|
|`/api/label-suggestions`|`GET /feature-jobs` · `POST /feature-train` · `GET /feature-models` · `GET /feature-train/{job_id}` · `POST /feature-train/{job_id}/cancel` · `GET /models` · `POST /generate` · `GET /` · `GET /batches` · `POST /batches` · `GET /batches/{batch_id}` · `POST /batches/{batch_id}/cancel` · `GET /stats` · `GET /{suggestion_id}` · `POST /{suggestion_id}/review` · `POST /{suggestion_id}/undo`|
|`/api/label-candidates`|`GET /setup` · `PUT /setup` · `POST /generate` · `GET /batches` · `POST /batches` · `GET /batches/{batch_id}` · `POST /batches/{batch_id}/cancel`|
|`/api/engine`|`GET /capabilities` · `POST /prepare` · `POST /train` · `GET /jobs` · `GET /status` · `POST /cancel` · `POST /evaluate` · `POST /predict` · `GET /artifacts` · `GET /artifacts/{name}` · `GET /image-artifacts/{index}`|
|`/api/training`|`GET /resume-states` · `GET /warm-start-parents` · `POST /start` · `POST /stop` · `POST /reservations/confirm-release` · `POST /reconnect` · `GET /status` · `GET /queue` · `GET /jobs` · `POST /input-preparation/preview`|
|`/api/evaluation`|`GET /results` · `GET /heatmap/{image_id}` · `GET /overkill-underkill` · `POST /zero-escape-calibrate` · `GET /zero-escape-calibrate` · `POST /benchmark` · `GET /model-comparisons/models` · `GET /model-comparisons/models/all` · `POST /model-comparisons` · `GET /model-comparisons` · `POST /model-comparisons/jobs` · `GET /model-comparisons/jobs` · `GET /model-comparisons/jobs/{job_id}` · `POST /model-comparisons/jobs/{job_id}/cancel` · `GET /model-comparisons/{comparison_id}` · `GET /model-comparisons/{comparison_id}/evidence-image` · `GET /model-comparisons/{comparison_id}/export` · `POST /reevaluate` · `GET /history` · `GET /history/{evaluation_id}` · `GET /history/{evaluation_id}/evidence-image`|
|`/api/model-deployments`|`GET /assess/{comparison_id}` · `GET /active` · `GET /history` · `POST /approve` · `POST /rollback`|
|`/api/automated-training`|`GET /capabilities` · `POST /start` · `GET /parents` · `GET /jobs` · `GET /jobs/{search_id}` · `POST /jobs/{search_id}/cancel`|
|`/api/geometry`|`POST /measure` · `GET /source-preview` · `GET /calibrations` · `GET /calibrations/{ref}` · `POST /calibrations/known-lengths` · `POST /calibrations/manual` · `GET /fixtures` · `POST /fixtures` · `GET /fixtures/{ref}/preview`|
|`/api/models`|`GET /capabilities` · `GET /decision-threshold`|
|`/api/model-execution`|`GET /capabilities` · `GET /recipes/{receipt_id}` · `GET /recipes` · `POST /recipes`|
|`/api/workers`|`GET /` · `POST /local/preflight`|
|`/api/onboarding`|`GET /` · `POST /dismiss` · `POST /example-dataset` · `POST /example-project`|
|`/api/provenance`|`GET /impact` · `GET /data-changes` · `GET /`|
|`/api/data-workbench`|`GET /diagnostics` · `POST /diagnostics` · `POST /derived` · `GET /derived` · `GET /derived/{identifier}` · `GET /derived/{identifier}/image` · `POST /derived/{identifier}/review` · `GET /derived-adoptions` · `POST /derived-adoptions` · `GET /derived-adoptions/{identifier}` · `GET /derived-adoptions/{identifier}/parent` · `GET /review-evaluations` · `GET /review-queues` · `POST /review-queues` · `POST /label-quality-analyses` · `GET /label-quality-analyses/{identifier}` · `GET /review-queues/{identifier}` · `POST /review-queues/{identifier}/advance`|
|`/api/team-data`|`GET /` · `POST /books` · `PUT /settings` · `GET /queue` · `GET /readiness` · `GET /images/{image_uuid}` · `POST /images/{image_uuid}/assign` · `POST /images/{image_uuid}/lease/acquire` · `POST /images/{image_uuid}/lease/renew` · `POST /images/{image_uuid}/lease/release` · `POST /images/{image_uuid}/review` · `POST /images/{image_uuid}/adjudicate` · `GET /quality/profiles` · `POST /quality/profiles` · `POST /quality/profiles/{profile_id}/reports` · `POST /quality/profiles/{profile_id}/retire` · `GET /quality/reports` · `GET /quality/reports/{report_id}` · `PUT /quality/gold-policy`|
|`/api/flow-workspace`|`GET /templates` · `POST /templates` · `POST /templates/{template_id}/map` · `GET /image-info` · `GET /comparisons` · `POST /comparisons`|
|`/api/flow-evaluations`|`POST /approvals/{revision_id}/runtime-preview` · `POST /approvals/{revision_id}/runtime-review` · `GET /approvals/active` · `POST /approvals` · `PUT /approvals/{revision_id}/select` · `POST /approvals/{revision_id}/qualify-package` · `GET /scope/{version_id}` · `GET /cohorts` · `POST /cohorts` · `GET /cohorts/{cohort_id}` · `POST /cohorts/{cohort_id}/truth-from-labels` · `GET /` · `POST /` · `GET /{evaluation_id}` · `POST /{evaluation_id}/review-queue`|
|`/api/image-truth`|`GET /` · `PUT /`|
|`/api/training-workspace`|`POST /readiness` · `GET /readiness` · `GET /tasks` · `POST /import-weights` · `POST /prefetch-weights` · `GET /prefetch-weights`|
|`/api/product-delivery`|`GET /packages` · `POST /packages/{identifier}/select` · `POST /packages/{identifier}/verify` · `GET /installation` · `GET /hardware` · `POST /diagnostics`|
|`/api/flowchart`|`GET /execution-resources` · `PUT /execution-resources` · `GET /draft` · `PUT /draft` · `GET /pipeline` · `POST /pipeline` · `GET /pipeline/active` · `GET /templates/single-detection` · `GET /templates/single-segmentation` · `GET /templates/detector-roi` · `GET /templates/fixed-roi` · `GET /templates/five-model-chain` · `GET /templates/conditional-inspection` · `POST /models/verify` · `GET /models/catalog` · `GET /pipelines` · `PUT /pipelines/{version_id}/activate` · `GET /changes` · `GET /pipeline/active-version` · `GET /pipeline/active/record` · `POST /pipeline/diff` · `GET /pipelines/{version_id}` · `GET /sample-images` · `POST /partial-runs/prepare` · `GET /partial-runs/{run_id}` · `POST /partial-runs/{run_id}/cancel` · `POST /run`|
|`/api/inspections`|`POST /runs` · `GET /runs` · `GET /review-queue` · `GET /runs/{run_id}` · `GET /runs/{run_id}/evidence-image` · `POST /runs/{run_id}/execute` · `PUT /runs/{run_id}/rows` · `PUT /runs/{run_id}/finish` · `POST /runs/{run_id}/reviews` · `GET /runs/{run_id}/export`|
|`/api/export`|`GET /flow/approval-prerequisites` · `POST /flow/preflight` · `GET /flow/preflights` · `GET /flow/preflights/{report_id}` · `POST /flow` · `GET /runtime-capabilities` · `POST /flow/optimize` · `GET /flow/optimization-jobs/{job_id}` · `POST /flow/optimization-jobs/{job_id}/cancel` · `GET /flow/optimization-jobs/{job_id}/approval-prerequisites` · `GET /flow/optimization-jobs/{job_id}/heldout-results/{index}` · `POST /flow/optimization-jobs/{job_id}/approve` · `POST /runtime`|
|`/api/report`|`POST /export` · `GET /view/{report_id}`|
|`/api/local-trace`|`GET /`|
|`/api/automation`|`GET /catalog`|
